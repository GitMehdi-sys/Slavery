"""Build per-track features with a separate, annotated-crop diagnostic."""

import json
import time

import torch
from meva_scale_extract import DEST, decode, prefix, ready, tracks_to_crops
from meva_scale_tracks import candidates, detect


@torch.inference_mode()
def automatic(net, detector, video):
    # There is no label, time stamp, identity, or annotation input here.
    hits = detect(detector, video, 1088)
    tracks = candidates(hits, video)
    views = tracks_to_crops(video, [x[1] for x in tracks])
    x = prefix(net, views)
    prior = torch.tensor([z[0] for z in tracks])
    objects = torch.tensor([z[2] for z in tracks])
    return {"x": x, "prior": prior, "objects": objects}, hits


def eval_cache(net, detector, baseline, rows, split):
    if split not in {"val", "test", "comparison"}:
        raise ValueError("Invalid evaluation partition")
    start = time.monotonic()
    data = []
    audit = {}
    DEST.mkdir(exist_ok=True)
    for row, raw in ready(rows):
        tag = row["recording"]
        video = decode(row, raw)
        entry, hits = automatic(net, detector, video)
        entry["recording"] = tag
        entry["source"] = {
            k: v
            for k, v in row.items()
            if k not in ("label", "track", "height", "span")
        }
        if split == "val":
            entry["label"] = row["label"]
        if split != "comparison":
            audit[tag] = {"baseline": detect(baseline, video, 640), "enhanced": hits}
            entry["diagnostic"] = prefix(net, tracks_to_crops(video, [row["track"]]))
        data.append(entry)
        if len(data) % 10 == 0 or len(data) == len(rows):
            print(
                split,
                len(data),
                "of",
                len(rows),
                "seconds",
                round(time.monotonic() - start, 1),
                flush=True,
            )
    if [d["recording"] for d in data] != [r["recording"] for r in rows]:
        raise ValueError("Incomplete partition")
    torch.save(data, DEST / f"{split}.pt")
    (DEST / f"{split}_boxes.json").write_text(json.dumps(audit, separators=(",", ":")))
    return data
