"""Stream indexed MEVA clips from public S3 into memory. Attribution in README.md."""

import hashlib
import json
import re
import struct
import subprocess
import time
from pathlib import Path

import numpy as np
import requests

INDEX = Path(__file__).with_name('meva_pilot.json')
BUCKET = 'https://mevadata-public-01.s3.amazonaws.com/drops-123-r13'
WINDOW = 180  # Six seconds at 30 fps.


def read_index(path=INDEX):
    rows = json.loads(path.read_text())
    days = {}
    for row in rows:
        tag = row['recording']
        if not re.fullmatch(
            r'\d{4}-\d\d-\d\d(?:\.\d\d-\d\d-\d\d){2}\.(?:admin|bus|hospital|school)\.G\d{3}', tag
        ):
            raise ValueError('Invalid MEVA recording ID')
        split = row['split']
        if split not in ('train', 'val') or days.setdefault(tag[:10], split) != split:
            raise ValueError('MEVA splits must be disjoint by recording day')
    return rows


def download_range(row, session):
    tag = row['recording']
    start, length = row['offset'], row['length']
    end = start + length - 1
    if not (0 < length <= 16_000_000 and 0 <= start <= end < row['file_size']):
        raise ValueError(f'Invalid MEVA range for {tag}')
    hour = row.get('bucket_hour', tag[11:13])
    if hour not in (tag[11:13], tag[20:22]):
        raise ValueError('Unexpected MEVA hour')
    url = f'{BUCKET}/{tag[:10]}/{hour}/{tag}.r13.avi'
    headers = {
        'Range': f'bytes={start}-{end}',
        'If-Match': f'"{row["etag"]}"',
        'Accept-Encoding': 'identity',
    }
    with session.get(url, headers=headers, stream=True, allow_redirects=False, timeout=(15, 60)) as response:
        expected = f'bytes {start}-{end}/{row["file_size"]}'
        if (
            response.status_code != 206
            or response.headers.get('Content-Range') != expected
            or response.headers.get('Content-Length') != str(length)
            or response.headers.get('Content-Encoding', 'identity') != 'identity'
        ):
            raise ValueError(f'Expected partial response for {tag}, got HTTP {response.status_code}')
        body = bytearray()
        for chunk in response.iter_content(65536):
            if len(body) + len(chunk) > length:
                raise ValueError(f'Oversized MEVA range for {tag}')
            body.extend(chunk)
    if len(body) != length:
        raise ValueError(f'Truncated MEVA range for {tag}')
    return body


def fetch_range(row, session=requests):
    # Re-request only the failed range. A bad status, header or checksum stops the run.
    for attempt in range(3):
        try:
            body = download_range(row, session)
            break
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
            if attempt == 2:
                raise
            time.sleep(2**attempt)
    if hashlib.sha256(body).hexdigest() != row['range_sha256']:
        tag = row['recording']
        raise ValueError(f'MEVA range failed verification for {tag}')
    return body


def unpack_h264(body):
    # MEVA's AVI video chunks have an eight-byte header and even-byte padding.
    packets = bytearray()
    pos = 0
    while pos < len(body):
        if pos + 8 > len(body):
            raise ValueError('Truncated AVI header')
        kind, size = struct.unpack_from('<4sI', body, pos)
        pos += 8
        end = pos + size
        if kind != b'00dc' or end + size % 2 > len(body):
            raise ValueError('Invalid AVI video packet')
        packets.extend(body[pos:end])
        pos = end + size % 2
    return packets


def read_frames(row, num_frames, size, session=requests):
    return decode_frames(row, fetch_range(row, session), num_frames, size)


def decode_frames(row, body, num_frames, size):
    # The indexed range starts at a keyframe and includes extra frames for H.264 reordering.
    packets = unpack_h264(body)
    start = row['skip_frames']
    selected = '+'.join(f'eq(n,{start + i * WINDOW // num_frames})' for i in range(num_frames))
    filters = f"select='{selected}',scale={size}:{size}:flags=area"
    command = [
        'ffmpeg',
        '-nostdin',
        '-v',
        'error',
        '-xerror',
        '-threads',
        '1',
        '-filter_threads',
        '1',
        '-f',
        'h264',
        '-i',
        'pipe:0',
        '-vf',
        filters,
        '-fps_mode',
        'passthrough',
        '-frames:v',
        str(num_frames),
        '-threads',
        '1',
        '-pix_fmt',
        'rgb24',
        '-f',
        'rawvideo',
        'pipe:1',
    ]
    out = subprocess.run(command, input=packets, stdout=subprocess.PIPE, timeout=60, check=True)
    if len(out.stdout) != num_frames * size * size * 3:
        raise ValueError(f'Incomplete MEVA clip for {row["recording"]}')
    return np.frombuffer(out.stdout, dtype=np.uint8).copy().reshape(num_frames, size, size, 3)
