"""Read public MEVA AVI indexes and map event centers to exact HTTP ranges."""

import hashlib
import re
import struct
import threading
import time

import meva_stream as ms
import numpy as np
import requests

LOCAL = threading.local()
OFFSETS = (-28, -20, -12, -4, 4, 12, 20, 28)


def session():
    if not hasattr(LOCAL, "http"):
        LOCAL.http = requests.Session()
    return LOCAL.http


def retry(func, *args):
    for attempt in range(4):
        try:
            return func(*args)
        except (requests.RequestException, TimeoutError):
            if attempt == 3:
                raise
            time.sleep(1 << attempt)


def index(tag):
    if not re.fullmatch(
        r"2018-03-\d\d(?:\.\d\d-\d\d-\d\d){2}\.(?:admin|bus|hospital|school)\.G\d{3}",
        tag,
    ):
        raise ValueError("Invalid recording name")
    hour = tag[20:22] if tag[14:16] == "55" else tag[11:13]
    url = f"{ms.BUCKET}/{tag[:10]}/{hour}/{tag}.r13.avi"
    with session().get(
        url,
        headers={"Range": "bytes=-200000", "Accept-Encoding": "identity"},
        allow_redirects=False,
        timeout=(10, 35),
    ) as res:
        res.raise_for_status()
        length = int(res.headers["Content-Range"].split("/")[-1])
        etag = res.headers["ETag"].strip('"')
        data = res.content
        if (
            res.status_code != 206
            or res.headers["Content-Range"]
            != f"bytes {length - len(data)}-{length - 1}/{length}"
        ):
            raise ValueError("Invalid index response")
    result = parse(data, length, etag)
    result[2]["bucket_hour"] = hour
    return result


def parse(data, length, etag):
    start = data.rfind(b"idx1")
    if start < 0 or start + 8 > len(data):
        raise ValueError("Missing AVI index")
    size = struct.unpack_from("<I", data, start + 4)[0]
    if size < 16 or size % 16 or start + 8 + size != len(data):
        raise ValueError("Unexpected index length")
    entries = (
        np.frombuffer(data, dtype="<u4", offset=start + 8)
        .reshape(-1, 4)
        .astype(np.int64)
    )
    if not np.all(entries[:, 0] == int.from_bytes(b"00dc", "little")):
        raise ValueError("Unexpected chunk type")
    positions = entries[:, 2]
    sizes = entries[:, 3] + 8 + entries[:, 3] % 2
    if not np.array_equal(np.diff(positions), sizes[:-1]):
        raise ValueError("Discontinuous AVI")
    last = length - size - 8
    base = last - positions[-1] - sizes[-1]
    locations = np.r_[positions + base, last]
    key = np.flatnonzero(entries[:, 1] & 16)
    return locations, key, {"file_size": length, "etag": etag}


def locate(row, idx, offsets=OFFSETS):
    locations, keys, attrs = idx
    start = row["center"] + offsets[0]
    end = row["center"] + offsets[-1] + 5
    if start < 0 or end >= len(locations) or not len(keys) or keys[0] > start:
        raise ValueError("Incomplete window")
    first = int(keys[keys <= start][-1])
    return dict(
        row,
        **attrs,
        first_frame=start,
        skip_frames=start - first,
        offset=int(locations[first]),
        length=int(locations[end] - locations[first]),
    )


def fetch(row):
    body = retry(ms.download_range, row, session())
    digest = hashlib.sha256(body).hexdigest()
    if row.get("range_sha256", digest) != digest:
        raise ValueError("Changed video range")
    return ms.unpack_h264(body), digest
