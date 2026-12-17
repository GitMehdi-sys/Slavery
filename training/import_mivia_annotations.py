"""Audit MIVIA annotations against decoded media and create fixed-context samples."""

import argparse
import csv
import json
import math
import random
from collections import defaultdict
from pathlib import Path

from media_audit import (
    inspect_video,
    safe_path,
    sha256_file,
    source_revision,
    write_json,
)

WINDOW_SECONDS = 4.0


def parse_annotation(data, actual_duration):
    meta = data['metadata']
    duration = float(meta['duration'])
    if not math.isfinite(duration) or duration <= 0 or abs(duration - actual_duration) > 0.05:
        raise ValueError('duration_mismatch')
    value = str(data['label']).lower()
    event = meta['event_type'].strip().lower()
    onset = float(data['timestamp'])
    if value == 'false' and event == 'normal' and onset == -1:
        return 'no_dumping', None
    if value != 'true' or event not in ('static dumping', 'dynamic dumping'):
        raise ValueError('invalid_label_or_event_type')
    if not 0 <= onset < min(duration, actual_duration):
        raise ValueError('invalid_onset')
    return event.replace(' ', '_'), onset


def audit_folder(root, folder, split, permission_ref, expected, errors):
    labels = sorted((folder / 'labels').glob('*.json'))
    videos = {p.name: p for p in (folder / 'videos').glob('*') if p.is_file()}
    if len(labels) != expected or len(videos) != expected:
        errors.append(
            {'folder': folder.name, 'expected_pairs': expected, 'labels': len(labels), 'videos': len(videos)}
        )
    used = set()
    rows = []
    for path in labels:
        try:
            safe_path(root, path.relative_to(root).as_posix())
            data = json.loads(path.read_text(encoding='utf-8-sig'))
            meta = data['metadata']
            name = meta['video_id']
            if not isinstance(name, str) or Path(name).name != name or not name.lower().endswith('.mp4'):
                raise ValueError('invalid_video_id')
            video = safe_path(root, (folder / 'videos' / name).relative_to(root).as_posix())
            if name in used:
                raise ValueError('duplicate_annotation')
            used.add(name)
            if name not in videos:
                raise ValueError('video_missing')
            duration, _ = inspect_video(video)
            label, onset = parse_annotation(data, duration)
            # Give both classes the same context. Short sources use their entire duration.
            length = min(duration, WINDOW_SECONDS)
            center = duration / 2 if onset is None else onset
            start = max(0, min(center - length / 2, duration - length))
            rows.append(
                {
                    'video_path': video.relative_to(root).as_posix(),
                    'session_id': f'{split}_{name}',
                    'start_seconds': f'{start:.6f}',
                    'end_seconds': f'{start + length:.6f}',
                    'label': label,
                    'onset_seconds': onset,
                    'split': split,
                    'permission_ref': permission_ref,
                    'time_of_day': meta.get('time_of_day', 'unknown'),
                    'lighting': meta.get('lighting', 'unknown'),
                    'annotation_sha256': sha256_file(path),
                    'video_sha256': sha256_file(video),
                }
            )
        except (KeyError, AttributeError, TypeError, ValueError, OSError, OverflowError) as exc:
            errors.append({'annotation': str(path.relative_to(root)), 'reason': str(exc)})
    for name in sorted(videos.keys() - used):
        errors.append({'video': f'{folder.name}/videos/{name}', 'reason': 'annotation_missing'})
    return rows


def stratify(rows, seed, fraction):
    groups = defaultdict(list)
    for row in rows:
        groups[row['label']].append(row)
    rng = random.Random(seed)
    for label in sorted(groups):
        group = groups[label]
        if len(group) < 2:
            raise ValueError(f'Insufficient development samples for {label}')
        rng.shuffle(group)
        for row in group[: max(1, round(len(group) * fraction))]:
            row['split'] = 'val'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path, default=Path('training/data/raw/mivia_iwdd500'))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--validation-fraction', type=float, default=0.15)
    parser.add_argument('--seed', type=int, default=17)
    parser.add_argument(
        '--permission-ref', required=True, help='Private organizer grant and terms reference.'
    )
    parser.add_argument('--include-public-test', action='store_true')
    args = parser.parse_args()
    if not args.permission_ref.strip() or not 0.05 <= args.validation_fraction <= 0.4:
        parser.error('Provide a grant reference and validation fraction between 0.05 and 0.4.')
    root = args.data_root.resolve()
    output = args.output or root / 'annotations.csv'
    errors = []
    rows = audit_folder(root, root / 'TRAINING_SET', 'train', args.permission_ref, 400, errors)
    if not errors:
        try:
            stratify(rows, args.seed, args.validation_fraction)
        except ValueError as exc:
            errors.append({'reason': str(exc)})
    if args.include_public_test:
        candidates = (
            [
                p
                for p in root.iterdir()
                if p.is_dir() and not p.name.startswith('.') and p.name != 'TRAINING_SET'
            ]
            if root.exists()
            else []
        )
        if len(candidates) != 1:
            errors.append({'reason': 'expected_one_public_test_folder'})
        else:
            rows.extend(audit_folder(root, candidates[0], 'test', args.permission_ref, 100, errors))
    audit = output.with_suffix('.audit.json')
    annotations_sha = None
    if not errors:
        output.parent.mkdir(parents=True, exist_ok=True)
        pending = output.with_suffix('.csv.tmp')
        with pending.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        annotations_sha = sha256_file(pending)
        pending.replace(output)
    write_json(
        audit,
        {
            'errors': errors,
            'verified_pairs': len(rows),
            'annotations_sha256': annotations_sha,
            'seed': args.seed,
            'validation_fraction': args.validation_fraction,
            'window_seconds': WINDOW_SECONDS,
            'source_commit': source_revision(),
            'permission_ref': args.permission_ref,
            'split_unit': 'video (session IDs unavailable)',
        },
    )
    if errors:
        raise SystemExit(f'Import failed. See {audit}. No new annotations published.')
    print(f'Wrote {len(rows)} rows to {output}')


if __name__ == '__main__':
    main()
