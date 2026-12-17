"""Fetch authorized MIVIA folders, retaining a local inventory for verified retries."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import gdown
from media_audit import inspect_video, safe_path, sha256_file, write_json

TRAINING_FOLDER = '1DgXQnvK3keGP9BKB-cqpixnKaNLl2746'
PUBLIC_TEST_FOLDER = '1OnA3rHn5uKAMEuHsQc11oxueTT-TQQwJ'


def check_index(folder_id, targets, root, index):
    """Compare a live listing to a separately saved Drive metadata snapshot."""
    if index is None:
        return {}
    known = index.get(folder_id, {})
    if len(known) != len(targets):
        raise ValueError('Drive snapshot count differs from the listing')
    sizes = {}
    for path, entry in targets.items():
        key = path.relative_to(root).as_posix()
        file_id, size = known.get(key, (None, None))
        if file_id != entry.id or not isinstance(size, int) or size <= 0:
            raise ValueError(f'Unexpected Drive ID, path or size: {key}')
        sizes[path] = size
    return sizes


def download(entry, path, previous, cookies, expected_bytes=None):
    if (
        previous
        and previous['id'] == entry.id
        and path.is_file()
        and (expected_bytes is None or previous['bytes'] == expected_bytes)
        and previous['bytes'] == path.stat().st_size
        and previous['sha256'] == sha256_file(path)
    ):
        return previous

    path.parent.mkdir(parents=True, exist_ok=True)
    # gdown skips any existing destination with resume=True. Resume into a staging
    # name only, never trusting a partial file at the published location.
    stage = path.with_suffix(path.suffix + '.part')
    stage.unlink(missing_ok=True)
    expected = None

    def progress(done, total):
        nonlocal expected
        expected = total

    result = gdown.download(
        id=entry.id,
        output=str(stage),
        quiet=True,
        resume=True,
        retries=2,
        timeout=(15, 60),
        progress=progress,
        **cookies,
    )
    if not result or not stage.is_file() or not stage.stat().st_size:
        raise ValueError('empty_download')
    if any(n is not None and stage.stat().st_size != n for n in (expected, expected_bytes)):
        raise ValueError('size_mismatch')
    if path.suffix.lower() == '.json':
        if not json.loads(stage.read_text(encoding='utf-8-sig'))['metadata']['video_id']:
            raise ValueError('missing_video_id')
    else:
        inspect_video(stage)
    record = {'id': entry.id, 'bytes': stage.stat().st_size, 'sha256': sha256_file(stage)}
    stage.replace(path)
    return record


def fetch_folder(folder_id, root, workers, expected, permission_ref, cookies_file=None, index=None):
    cookies = {'use_cookies': bool(cookies_file), 'cookies_file': cookies_file}
    inventory = root / f'.{folder_id}.json'
    previous = json.loads(inventory.read_text())['files'] if inventory.exists() else {}
    report = {
        'folder_id': folder_id,
        'permission_ref': permission_ref,
        'expected_pairs': expected,
        'files': {},
        'errors': {},
        'complete': False,
    }
    try:
        entries = gdown.download_folder(
            id=folder_id, output=str(root) + '/', quiet=True, skip_download=True, timeout=(15, 60), **cookies
        )
        targets = {}
        for entry in entries or []:
            relative = Path(entry.local_path).relative_to(root)
            path = safe_path(root, relative.as_posix())
            if (
                len(relative.parts) != 3
                or (path.parent.name, path.suffix.lower()) not in {('videos', '.mp4'), ('labels', '.json')}
                or path in targets
            ):
                raise ValueError(f'Unexpected or duplicate destination: {relative}')
            targets[path] = entry
        folder_name = {TRAINING_FOLDER: 'TRAINING_SET', PUBLIC_TEST_FOLDER: 'VALIDATION_SET'}.get(folder_id)
        if folder_name and any(p.parent.parent != root / folder_name for p in targets):
            raise ValueError(f'Expected the official {folder_name} folder')
        if {p.stem for p in targets if p.parent.name == 'videos'} != {
            p.stem for p in targets if p.parent.name == 'labels'
        }:
            raise ValueError('Video and label filenames do not match')
        sizes = check_index(folder_id, targets, root, index)
        if (
            len(targets) != expected * 2
            or sum(p.parent.name == 'videos' for p in targets) != expected
            or len({e.id for e in targets.values()}) != len(targets)
            or len({p.parent.parent for p in targets}) != 1
        ):
            raise ValueError(f'Expected {expected} distinct videos and labels, listed {len(targets)} files')
    except Exception as exc:
        report['errors']['listing'] = str(exc)
        report['files'] = previous
        write_json(inventory, report)
        raise SystemExit(f'Listing failed. See {inventory}') from exc

    # Preserve previously verified entries even if interrupted while rechecking a large folder.
    report['files'] = {key: value for key, value in previous.items() if root / key in targets}
    write_json(inventory, report)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {}
        for path, entry in targets.items():
            key = path.relative_to(root).as_posix()
            jobs[pool.submit(download, entry, path, previous.get(key), cookies, sizes.get(path))] = key
        for job in as_completed(jobs):
            key = jobs[job]
            try:
                report['files'][key] = job.result()
            except Exception as exc:  # noqa: BLE001 - record every failed worker in the inventory
                report['files'].pop(key, None)
                report['errors'][key] = str(exc)
            write_json(inventory, report)
    if report['errors']:
        raise SystemExit(f'{len(report["errors"])} failed downloads. See {inventory}')
    report['complete'] = True
    write_json(inventory, report)
    print(f'Verified {len(targets)} files. Inventory: {inventory}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('training/data/raw/mivia_iwdd500'))
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument(
        '--permission-ref', required=True, help='Reference to written terms stored outside Git.'
    )
    parser.add_argument(
        '--drive-index', type=Path, help='Private JSON snapshot of Drive IDs and byte counts.'
    )
    parser.add_argument('--cookies-file', help='Optional private gdown cookies for authorized access.')
    parser.add_argument('--include-public-test', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.workers <= 12 or not args.permission_ref.strip():
        parser.error('Provide a grant reference and 1 to 12 workers.')
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    index = json.loads(args.drive_index.read_text()) if args.drive_index else None
    fetch_folder(TRAINING_FOLDER, root, args.workers, 400, args.permission_ref, args.cookies_file, index)
    if args.include_public_test:
        fetch_folder(
            PUBLIC_TEST_FOLDER, root, args.workers, 100, args.permission_ref, args.cookies_file, index
        )


if __name__ == '__main__':
    main()
