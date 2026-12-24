"""Range-checked MEVA stream, hardware decoding and frozen prefix of Video Swin Tiny."""

import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import meva_ranges as mr
import requests
import torch
from torch.nn import functional as F

DEST = Path("scale")
SIDE = 160


def frames(raw):
    import PyNvVideoCodec as nv

    demux = nv.CreateDemuxer(callback=io.BytesIO(raw).readinto)
    dec = nv.CreateDecoder(
        gpuid=0,
        codec=nv.cudaVideoCodec.H264,
        usedevicememory=True,
        outputColorType=nv.OutputColorType.RGB,
    )
    for packet in demux:
        yield from dec.Decode(packet)


def decode(row, raw, offsets=mr.OFFSETS):
    take = [row["skip_frames"] + k - offsets[0] for k in offsets]
    x = []
    for j, frame in enumerate(frames(raw)):
        if j in take:
            x.append(torch.from_dlpack(frame).clone())
        if j == take[-1]:
            break
    if len(x) != len(take):
        raise ValueError(f"Decoded only {len(x)} selected frames")
    return torch.stack(x)


def tracks_to_crops(frames, tracks):
    # Keep some absolute displacement while following a moving person.
    b = torch.as_tensor(tracks, device=frames.device, dtype=torch.float32)
    xy = (b[..., :2] + b[..., 2:]) / 2
    target = xy * 0.65 + xy.mean(1, keepdim=True) * 0.35
    size = (b[..., 2:] - b[..., :2]).amax(-1).median(1).values.clamp_min(36) * 1.65
    t = torch.linspace(-0.5, 0.5, SIDE, device=b.device)
    grid = torch.stack(torch.meshgrid(t, t, indexing="xy"), -1)
    grids = target[:, :, None, None, :] + size[:, None, None, None, None] * grid
    grids = 2 * grids / grids.new_tensor([frames.shape[2] - 1, frames.shape[1] - 1]) - 1
    all_views = grids.transpose(0, 1).reshape(len(frames), -1, SIDE, 2)
    sampled = F.grid_sample(
        frames.permute(0, 3, 1, 2).float(),
        all_views,
        align_corners=True,
        padding_mode="border",
    )
    return (
        sampled.view(len(frames), 3, len(b), SIDE, SIDE)
        .permute(2, 1, 0, 3, 4)
        .round()
        .byte()
    )


@torch.inference_mode()
def prefix(net, clips):
    x = clips.float() / 255.0
    x = (
        x - x.new_tensor([0.485, 0.456, 0.406])[None, :, None, None, None]
    ) / x.new_tensor([0.229, 0.224, 0.225])[None, :, None, None, None]
    with torch.autocast("cuda", dtype=torch.float16):
        x = net.pos_drop(net.patch_embed(x))
        for block in list(net.features.children())[:-1]:
            x = block(x)
    if not torch.isfinite(x).all():
        raise ValueError("Bad prefix features")
    return x.half().cpu()


def get(row):
    raw, digest = mr.fetch(row)
    return dict(row, range_sha256=digest), raw


def ready(rows, downloaders=7):
    with ThreadPoolExecutor(downloaders) as pool:
        it = iter(rows)
        pending = [
            pool.submit(get, next(it)) for _ in range(min(len(rows), downloaders * 2))
        ]
        for row in rows:
            job = pending.pop(0)
            if new := next(it, None):
                pending.append(pool.submit(get, new))
            try:
                yield job.result()
            except (
                requests.RequestException,
                ValueError,
                RuntimeError,
                TimeoutError,
            ) as e:
                print("Download error", row["recording"], type(e).__name__, flush=True)


@torch.inference_mode()
def training_crop(pair):
    row, raw = pair
    try:
        video = decode(row, raw)
        if any(
            t[2] > video.shape[2] + 2 or t[3] > video.shape[1] + 2 for t in row["track"]
        ):
            raise ValueError("Geometry out of bounds")
        x = tracks_to_crops(video, [row["track"]])
        return row, x
    except (requests.RequestException, ValueError, RuntimeError, TimeoutError) as e:
        print("Decode error", row["recording"], str(e)[:110], flush=True)
        return row, None


def train_cache(net, rows, workers=2):
    DEST.mkdir(exist_ok=True)
    start = time.monotonic()
    complete = []
    with ThreadPoolExecutor(workers) as pool:
        for block in range(0, len(rows), 100):
            file = DEST / f"batch{block}.pt"
            if file.exists():
                previous = torch.load(file, weights_only=True)["rows"]
                expected = rows[block : block + 100]
                if len(previous) != len(expected) or any(
                    (a["recording"], a["event"], a["label"], a["track"])
                    != (b["recording"], b["event"], b["label"], b["track"])
                    or b.get("range_sha256", a["range_sha256"]) != a["range_sha256"]
                    for a, b in zip(previous, expected, strict=True)
                ):
                    raise ValueError(
                        "Incompatible feature cache. Start with a fresh scale directory."
                    )
                complete.extend(previous)
                continue
            pending = []
            batch = []
            feats = []
            good = []

            def finish(pending=pending, batch=batch, good=good, feats=feats):
                row, x = pending.pop(0).result()
                if x is not None:
                    batch.append(x)
                    good.append(row)
                if len(batch) >= 12:
                    feats.append(prefix(net, torch.cat(batch)))
                    batch.clear()

            for pair in ready(rows[block : block + 100]):
                pending.append(pool.submit(training_crop, pair))
                if len(pending) >= workers + 1:
                    finish()
            while pending:
                finish()
            if batch:
                feats.append(prefix(net, torch.cat(batch)))
            if len(good) != len(rows[block : block + 100]):
                raise RuntimeError(
                    "Not all windows decoded. Resume to retry this batch."
                )
            if not feats:
                raise RuntimeError("No valid clips in batch")
            torch.save({"rows": good, "x": torch.cat(feats)}, file)
            complete.extend(good)
            print(
                "Verified training",
                len(complete),
                "of",
                len(rows),
                "elapsed",
                round(time.monotonic() - start, 1),
                flush=True,
            )
            (DEST / "training.json").write_text(
                json.dumps(complete, separators=(",", ":"))
            )
    return complete


def resolve(sets, jobs):
    indexed = {}
    for split, rows in sets.items():
        indexed[split] = []
        for r in rows:
            try:
                indexed[split].append(mr.locate(r, jobs[r["recording"]].result()))
            except (
                requests.RequestException,
                ValueError,
                RuntimeError,
                TimeoutError,
            ) as e:
                print("Unresolved", split, r["recording"], type(e).__name__, flush=True)
        print(split, len(indexed[split]), "of", len(rows), flush=True)
    return indexed
