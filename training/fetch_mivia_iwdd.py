#!/usr/bin/env python3
"""Fetch the official MIVIA-IWDD training and public test folders from Google Drive."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import gdown


TRAINING_FOLDER = '1DgXQnvK3keGP9BKB-cqpixnKaNLl2746'
PUBLIC_TEST_FOLDER = '1OnA3rHn5uKAMEuHsQc11oxueTT-TQQwJ'


def fetch_folder(folder_id: str, output_root: Path, workers: int) -> tuple[int, int]:
    entries = gdown.download_folder(
        id=folder_id,
        output=str(output_root) + '/',
        quiet=True,
        skip_download=True,
        use_cookies=False,
    )
    if not entries:
        raise RuntimeError(f'No files listed for Google Drive folder {folder_id}.')
    for entry in entries:
        Path(entry.local_path).parent.mkdir(parents=True, exist_ok=True)

    pending = [entry for entry in entries if not (Path(entry.local_path).is_file() and Path(entry.local_path).stat().st_size > 0)]
    failures = []
    completed = len(entries) - len(pending)
    print(f'{folder_id}: {completed} already present, fetching {len(pending)} files with {workers} workers.', flush=True)

    def fetch(entry):
        result = gdown.download(
            url=f'https://drive.google.com/uc?id={entry.id}',
            output=entry.local_path,
            quiet=True,
            use_cookies=False,
            resume=True,
            retries=0,
            timeout=(15, 45),
        )
        return entry, result

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch, entry): entry for entry in pending}
        for index, future in enumerate(as_completed(futures), start=1):
            entry = futures[future]
            try:
                _, result = future.result()
                if not result or not Path(entry.local_path).is_file() or Path(entry.local_path).stat().st_size == 0:
                    failures.append(entry.path)
                if index % 20 == 0 or index == len(pending):
                    print(f'{folder_id}: {index}/{len(pending)} files handled.', flush=True)
            except Exception as exc:  # retain all failures for a useful final report
                failures.append(f'{entry.path}: {exc}')

    if failures:
        raise RuntimeError('Download failures:\n' + '\n'.join(failures))
    return len(entries), len(pending)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('training/data/raw/mivia_iwdd500'))
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--include-public-test', action='store_true', help='Also fetch the official 100-video public test set.')
    args = parser.parse_args()
    if not 1 <= args.workers <= 12:
        raise SystemExit('--workers must be between 1 and 12.')

    args.output.mkdir(parents=True, exist_ok=True)
    total_files = 0
    for folder_id in [TRAINING_FOLDER, *([PUBLIC_TEST_FOLDER] if args.include_public_test else [])]:
        count, _ = fetch_folder(folder_id, args.output, args.workers)
        total_files += count
    print(f'Finished. {total_files} dataset files are present under {args.output}.')


if __name__ == '__main__':
    main()
