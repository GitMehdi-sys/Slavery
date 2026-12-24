"""Stream six-second windows and return only anonymous within-window observations."""

import hashlib
import json
import time
from pathlib import Path
from types import SimpleNamespace

import meva_ranges as mr
from meva_scale_extract import decode, ready
from torch.nn import functional as F

TIMES = tuple(range(-90, 91, 10))
OBJECTS = {24, 26, 28, 39, 41, 73}
WEIGHTS = {
    "yolo11n-pose.pt": "869e83fcdffdc7371fa4e34cd8e51c838cc729571d1635e5141e3075e9319dc0",
    "yolo11s.pt": "85a76fe86dd8afe384648546b56a7a78580c7cb7b404fc595f97969322d502d5",
}


def models():
    from ultralytics import YOLO
    from ultralytics.utils.downloads import attempt_download_asset

    result = []
    for name, digest in WEIGHTS.items():
        path = Path(attempt_download_asset(name))
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Unexpected detector weights")
        result.append(YOLO(str(path)))
    return result


def observe(pose, objects, frames, device=0):
    from ultralytics.trackers.byte_tracker import BYTETracker

    cfg = SimpleNamespace(
        track_high_thresh=0.25,
        track_low_thresh=0.1,
        new_track_thresh=0.25,
        track_buffer=4,
        match_thresh=0.9,
        fuse_score=True,
    )
    tracker = BYTETracker(cfg)
    # Keep aspect ratio approximately constant. Both networks see the same resized frames.
    h, w = frames.shape[1:3]
    rh, rw = (max(32, round(960 * side / max(h, w) / 32) * 32) for side in (h, w))
    output = []
    for batch in frames.split(8):
        images = (
            F.interpolate(
                batch.permute(0, 3, 1, 2).float(),
                (rh, rw),
                mode="bilinear",
                align_corners=False,
            )
            / 255.0
        )
        args = {
            "imgsz": 960,
            "device": device,
            "conf": 0.1,
            "max_det": 55,
            "verbose": False,
            "save": False,
        }
        poses = pose.predict(images.contiguous(), **args)
        items = objects.predict(images.contiguous(), **args)
        for p, d in zip(poses, items, strict=True):
            detected = p.boxes.cpu().numpy()
            tracks = tracker.update(detected)
            kpts = p.keypoints.data.cpu().numpy()
            people = []
            for tr in tracks:
                # ByteTrack returns the matched detection index in its final column.
                j = int(tr[-1])
                if not 0 <= j < len(kpts):
                    raise ValueError("Pose association index out of bounds")
                joints = kpts[j, [5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]]
                people.append(
                    [
                        int(tr[4]),
                        tr[:4].round(2).tolist(),
                        round(float(tr[5]), 3),
                        joints.round(3).tolist(),
                    ]
                )
            objects_seen = [
                v
                for v in d.boxes.data.cpu().numpy().round(3).tolist()
                if int(v[5]) in OBJECTS
            ]
            output.append([people, objects_seen])
    if len(output) != len(TIMES):
        raise ValueError("Expected 19 frames")
    return {"shape": [rw, rh], "frames": output}


def extract(sources, indexes, pose, objects, dest):
    dest.mkdir(parents=True, exist_ok=True)
    rows = [mr.locate(r, indexes[r["recording"]].result(), TIMES) for r in sources]
    pending = [
        row
        for row in rows
        if not (dest / f"{row['recording']}-{row['center']}.json").exists()
    ]
    start = time.monotonic()
    for i, (row, raw) in enumerate(ready(pending), 1):
        frames = decode(row, raw, TIMES)
        obs = observe(pose, objects, frames)
        path = dest / f"{row['recording']}-{row['center']}.json"
        path.write_text(json.dumps(dict(source=row, **obs), separators=(",", ":")))
        if i <= 2 or i % 20 == 0 or i == len(pending):
            print(
                i,
                len(pending),
                "seconds",
                round(time.monotonic() - start, 1),
                flush=True,
            )
    data = [
        json.loads((dest / f"{r['recording']}-{r['center']}.json").read_text())
        for r in rows
    ]
    for r, obs in zip(rows, data, strict=True):
        if any(obs["source"][k] != v for k, v in r.items()):
            raise ValueError("Stale observations")
    import gzip

    with gzip.open(dest / "traces.json.gz", "wt") as f:
        json.dump(data, f, separators=(",", ":"))


if __name__ == "__main__":
    import argparse
    from concurrent.futures import ThreadPoolExecutor

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--work-dir", type=Path, default=Path(__file__).parent / "outputs" / "handling"
    )
    args = parser.parse_args()
    sources = json.loads((args.work_dir / "sources.json").read_text())
    with ThreadPoolExecutor(6) as pool:
        jobs = {
            t: pool.submit(mr.retry, mr.index, t)
            for t in sorted({r["recording"] for r in sources})
        }
        extract(sources, jobs, *models(), args.work_dir / "observations")
