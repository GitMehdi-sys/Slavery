#!/usr/bin/env python3
"""Convert MIVIA-IWDD JSON onset labels into this project's clip manifest."""

import argparse
import csv
import json
import random
from pathlib import Path


def load_rows(data_root: Path, folder_name: str, official_split: str, permission_ref: str):
    folder = data_root / folder_name
    labels_dir = folder / 'labels'
    videos_dir = folder / 'videos'
    label_files = sorted(labels_dir.glob('*.json'))
    rows = []
    for label_file in label_files:
        data = json.loads(label_file.read_text(encoding='utf-8'))
        metadata = data.get('metadata') or {}
        video_name = metadata.get('video_id') or f'{label_file.stem}.mp4'
        duration = float(metadata.get('duration') or 0)
        video_path = videos_dir / video_name
        if duration <= 0 or not video_path.is_file():
            print(f'Skipping incomplete item: {video_name}')
            continue
        if data.get('label') == 'true':
            event_type = str(metadata.get('event_type', '')).strip().lower()
            if event_type not in ('static dumping', 'dynamic dumping'):
                print(f'Skipping positive clip with unknown event type: {video_name}')
                continue
            label = event_type.replace(' ', '_')
            onset = float(data.get('timestamp', -1))
            if onset < 0 or onset > duration:
                print(f'Skipping positive clip with invalid onset: {video_name}')
                continue
            start, end = max(0.0, onset - 3.0), min(duration, onset + 10.0)
        elif data.get('label') == 'false':
            label = 'no_dumping'
            start, end = 0.0, duration
        else:
            print(f'Skipping clip with invalid label: {video_name}')
            continue
        rows.append({
            'video_path': str(video_path.relative_to(data_root)).replace('\\', '/'),
            'start_seconds': f'{start:.3f}',
            'end_seconds': f'{end:.3f}',
            'label': label,
            'session_id': f'{official_split}_{video_name}',
            'split': official_split,
            'permission_ref': permission_ref,
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path, default=Path('training/data/raw/mivia_iwdd500'))
    parser.add_argument('--output', type=Path, default=Path('training/data/raw/mivia_iwdd500/annotations.csv'))
    parser.add_argument('--validation-fraction', type=float, default=0.15)
    parser.add_argument('--seed', type=int, default=17)
    parser.add_argument('--permission-ref', required=True, help='Reference to the organizer access grant stored outside Git.')
    parser.add_argument('--include-public-test', action='store_true', help='Include the separate official public test set as test rows.')
    args = parser.parse_args()
    if not 0.05 <= args.validation_fraction <= 0.4:
        raise SystemExit('--validation-fraction must be between 0.05 and 0.4.')

    root = args.data_root.resolve()
    dev_rows = load_rows(root, 'TRAINING_SET', 'train', args.permission_ref)
    if not dev_rows:
        raise SystemExit(f'No MIVIA training annotations found under {root / "TRAINING_SET"}. Run fetch_mivia_iwdd.py first.')
    rng = random.Random(args.seed)
    by_label = {}
    for row in dev_rows:
        by_label.setdefault(row['label'], []).append(row)
    train_rows, val_rows = [], []
    for label, label_rows in sorted(by_label.items()):
        rng.shuffle(label_rows)
        if len(label_rows) < 2:
            raise SystemExit(f'Need at least two clips for class {label!r} to create train/validation splits.')
        validation_count = max(1, round(len(label_rows) * args.validation_fraction))
        for row in label_rows[:validation_count]:
            row['split'] = 'val'
            val_rows.append(row)
        for row in label_rows[validation_count:]:
            row['split'] = 'train'
            train_rows.append(row)

    rows = train_rows + val_rows
    if args.include_public_test:
        public_test_dirs = [path for path in root.iterdir() if path.is_dir() and path.name != 'TRAINING_SET']
        if len(public_test_dirs) != 1:
            raise SystemExit(f'Expected one public test folder beside TRAINING_SET, found {[p.name for p in public_test_dirs]}')
        test_rows = load_rows(root, public_test_dirs[0].name, 'test', args.permission_ref)
        if not test_rows:
            raise SystemExit('Public test annotations are not present. Re-run fetch_mivia_iwdd.py --include-public-test.')
        rows.extend(test_rows)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    fields = ['video_path', 'start_seconds', 'end_seconds', 'label', 'session_id', 'split', 'permission_ref']
    with args.output.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    counts = {}
    for row in rows:
        key = (row['split'], row['label'])
        counts[key] = counts.get(key, 0) + 1
    for (split, label), count in sorted(counts.items()):
        print(f'{split:5s} {label:16s} {count:4d}')
    print(f'Wrote {len(rows)} rows to {args.output}')


if __name__ == '__main__':
    main()
