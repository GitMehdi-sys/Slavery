"""Shared verification for acquisition, cleaning and training."""

import csv
import hashlib
import json
import math
import subprocess
from pathlib import Path

import cv2


def sha256_file(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    tmp.replace(path)


def source_revision():
    try:
        return subprocess.check_output(
            ['git', 'rev-parse', 'HEAD'],
            cwd=Path(__file__).parent,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return 'unversioned'


def safe_path(root, name):
    relative = Path(name)
    if relative.is_absolute() or '..' in relative.parts or '\\' in name or ':' in name:
        raise ValueError('video_path_outside_data_root')
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('video_path_outside_data_root')
    return path


def inspect_video(path):
    """Fully decode once. Reject premature EOF even if the header reports a valid duration."""
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        if not cap.isOpened():
            raise ValueError('video_unreadable')
        fps = cap.get(cv2.CAP_PROP_FPS)
        count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if not (
            math.isfinite(fps) and fps > 0 and math.isfinite(count) and count > 0 and count == int(count)
        ):
            raise ValueError('invalid_video_metadata')
        decoded = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if frame is None or not frame.size:
                raise ValueError('clip_decode_failed')
            decoded += 1
        if decoded != count:
            raise ValueError('clip_decode_failed')
        return decoded / fps, decoded
    except cv2.error as exc:
        raise ValueError('clip_decode_failed') from exc
    finally:
        cap.release()


def read_manifest(path, data_root, splits):
    """Check partition isolation globally. Only open media belonging to requested splits."""
    card_path = path.with_suffix('.card.json')
    if card_path.exists():
        card = json.loads(card_path.read_text())
        if card['rejected_clips'] or card['manifest_sha256'] != sha256_file(path):
            raise ValueError('Failed cleaning audit or modified manifest')
    with path.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    seen = {}
    selected = []
    for row in rows:
        split = row['split']
        if row['status'] != 'valid' or not row['permission_ref'] or split not in {'train', 'val', 'test'}:
            raise ValueError('Manifest contains unverified rows')
        for field in ('session_id', 'video_sha256', 'video_path'):
            key = (field, row[field])
            if not row[field] or seen.setdefault(key, split) != split:
                raise ValueError(f'Missing or leaked {field}')
        if split in splits:
            video = safe_path(data_root, row['video_path'])
            if sha256_file(video) != row['video_sha256']:
                raise ValueError(f'Video changed since cleaning: {video}')
            selected.append(row)
    if {row['split'] for row in selected} != set(splits):
        raise ValueError(f'Missing one or more splits: {sorted(splits)}')
    return selected
