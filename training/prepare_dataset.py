#!/usr/bin/env python3
"""Validate clip annotations and write a clean, session-safe training manifest.

Expected CSV columns:
video_path,start_seconds,end_seconds,label,session_id,split,permission_ref
"""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

import cv2


REQUIRED_COLUMNS = {
    'video_path', 'start_seconds', 'end_seconds', 'label',
    'session_id', 'split', 'permission_ref',
}
VALID_SPLITS = {'train', 'val', 'test'}
NORMATIVE_LABELS = {'good', 'bad', 'positive', 'negative', 'karma', 'deserves_penalty'}
MIN_CLIP_SECONDS = 0.5


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def probe_clip(path: Path, start: float, end: float) -> tuple[bool, str, float, int]:
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return False, 'video_unreadable', 0.0, 0
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration = frame_count / fps if fps > 0 else 0.0
        if fps <= 0 or frame_count <= 0 or duration <= 0:
            return False, 'invalid_video_metadata', duration, frame_count
        if start < 0 or end <= start or end > duration + 0.05:
            return False, 'invalid_clip_times', duration, frame_count
        if end - start < MIN_CLIP_SECONDS:
            return False, 'clip_too_short', duration, frame_count

        # Decode 8 evenly spaced frames so files with bad indexes or corrupt
        # sections are rejected before the slower training run starts.
        decoded = 0
        for time_s in [start + (end - start) * i / 7 for i in range(8)]:
            cap.set(cv2.CAP_PROP_POS_MSEC, time_s * 1000)
            ok, frame = cap.read()
            if ok and frame is not None and frame.size:
                decoded += 1
        if decoded < 6:
            return False, 'clip_decode_failed', duration, frame_count
        return True, '', duration, frame_count
    finally:
        cap.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path, default=Path('training/data/raw'))
    parser.add_argument('--annotations', type=Path, default=Path('training/data/raw/annotations.csv'))
    parser.add_argument('--output', type=Path, default=Path('training/data/cleaned/manifest.csv'))
    parser.add_argument('--rejected', type=Path, default=Path('training/data/cleaned/rejected.csv'))
    args = parser.parse_args()

    root = args.data_root.resolve()
    with args.annotations.open(newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"Missing annotation columns: {', '.join(sorted(missing))}")
        rows = list(reader)
    if not rows:
        raise SystemExit('No annotations found. Add rows for authorized, labeled action clips first.')

    prepared = []
    hash_groups: dict[str, set[str]] = {}
    session_splits: dict[str, set[str]] = {}
    for row_number, row in enumerate(rows, start=2):
        item = {key: (value or '').strip() for key, value in row.items() if key}
        item.update({'source_row': str(row_number), 'status': 'rejected', 'reason': ''})
        try:
            relative = Path(item['video_path'])
            path = (root / relative).resolve()
            if not path.is_relative_to(root):
                raise ValueError('video_path_outside_data_root')
            if not path.is_file():
                raise ValueError('video_missing')
            label = '_'.join(item['label'].lower().split())
            if not label:
                raise ValueError('label_missing')
            if label in NORMATIVE_LABELS:
                raise ValueError('use_observable_action_labels_not_moral_ratings')
            if not item['session_id']:
                raise ValueError('session_id_missing')
            if item['split'] not in VALID_SPLITS:
                raise ValueError('split_must_be_train_val_or_test')
            if not item['permission_ref']:
                raise ValueError('permission_reference_missing')
            start, end = float(item['start_seconds']), float(item['end_seconds'])
            if not (math.isfinite(start) and math.isfinite(end)):
                raise ValueError('invalid_clip_times')
            ok, reason, duration, frame_count = probe_clip(path, start, end)
            if not ok:
                raise ValueError(reason)
            digest = sha256_file(path)
            item.update({
                'video_path': path.relative_to(root).as_posix(),
                'label': label,
                'start_seconds': f'{start:.3f}',
                'end_seconds': f'{end:.3f}',
                'duration_seconds': f'{duration:.3f}',
                'frame_count': str(frame_count),
                'video_sha256': digest,
                'status': 'valid',
            })
            hash_groups.setdefault(digest, set()).add(item['split'])
            session_splits.setdefault(item['session_id'], set()).add(item['split'])
        except (ValueError, OSError) as exc:
            item['reason'] = str(exc)
        prepared.append(item)

    for item in prepared:
        if item['status'] != 'valid':
            continue
        if len(session_splits.get(item['session_id'], ())) > 1:
            item.update(status='rejected', reason='session_split_leakage')
        elif len(hash_groups.get(item['video_sha256'], ())) > 1:
            item.update(status='rejected', reason='duplicate_video_split_leakage')

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.rejected.parent.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys([*REQUIRED_COLUMNS, 'duration_seconds', 'frame_count', 'video_sha256', 'source_row', 'status', 'reason']))
    valid = [row for row in prepared if row['status'] == 'valid']
    rejected = [row for row in prepared if row['status'] != 'valid']
    for output_path, output_rows in ((args.output, valid), (args.rejected, rejected)):
        with output_path.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(output_rows)

    summary = {
        'rows_seen': len(prepared),
        'valid_clips': len(valid),
        'rejected_clips': len(rejected),
        'rejection_reasons': {},
        'clips_by_split': {},
        'clips_by_label': {},
    }
    for row in rejected:
        summary['rejection_reasons'][row['reason']] = summary['rejection_reasons'].get(row['reason'], 0) + 1
    for row in valid:
        summary['clips_by_split'][row['split']] = summary['clips_by_split'].get(row['split'], 0) + 1
        summary['clips_by_label'][row['label']] = summary['clips_by_label'].get(row['label'], 0) + 1
    print(json.dumps(summary, indent=2))
    print(f"Clean manifest: {args.output}\nRejected rows: {args.rejected}")


if __name__ == '__main__':
    main()
