"""Stream selected public Street Scene training clips without writing frames to disk."""

import hashlib
import json
import struct
import zlib
from pathlib import Path

import cv2
import numpy as np
import requests

INDEX = Path(__file__).with_suffix(".json")
SOURCE = "https://zenodo.org/records/10870472/files/StreetScene.zip?download=1"


def read_window(window, archive_size, session):
    start = window["offset"]
    length = window["length"]
    end = start + length - 1
    if not 0 < length < 32_000_000 or not 0 <= start <= end < archive_size:
        raise ValueError("Invalid Street Scene range")
    headers = {"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"}
    with session.get(SOURCE, headers=headers, timeout=(15, 90), stream=True) as response:
        if (
            response.status_code != 206
            or response.headers.get("Content-Range") != f"bytes {start}-{end}/{archive_size}"
        ):
            raise ValueError("Expected a partial response for the pinned archive")
        data = response.raw.read(length + 1)
    if len(data) != length or hashlib.sha256(data).hexdigest() != window["sha256"]:
        raise ValueError("Street Scene range failed verification")
    return data


def frames(window, data):
    """Yield BGR frames from verified consecutive local ZIP entries in the training split."""
    pos = 0
    for i in range(window["first_frame"], window["first_frame"] + window["frames"]):
        header = struct.unpack_from("<4s5H3I2H", data, pos)
        sig, _, flags, codec, _, _, crc, size, original, name_len, extra = header
        name = data[pos + 30 : pos + 30 + name_len].decode("ascii")
        if sig != b"PK\x03\x04" or flags or codec not in (0, 8):
            raise ValueError("Unexpected archive format")
        if name != f"StreetScene/Train/{window['sequence']}/{i:05}.jpg":
            raise ValueError("Frame sequence changed")
        start = pos + 30 + name_len + extra
        pos = start + size
        jpeg = data[start:pos]
        if codec == 8:
            jpeg = zlib.decompress(jpeg, -15)
        if len(jpeg) != original or zlib.crc32(jpeg) != crc:
            raise ValueError("Bad JPEG checksum")
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if image is None or image.shape != (720, 1280, 3):
            raise ValueError("Bad Street Scene frame")
        yield image
    if pos != len(data):
        raise ValueError("Unexpected trailing data")


if __name__ == "__main__":
    index = json.loads(INDEX.read_text())
    with requests.Session() as client:
        for row in index["windows"]:
            blob = read_window(row, index["archive_size"], client)
            print(row["sequence"], sum(1 for _ in frames(row, blob)), "frames verified", flush=True)
