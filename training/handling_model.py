"""Fit and evaluate centered object-handling windows. No legality or identity prediction."""

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
from handling_split import GROUPS as SOURCE_LABELS
from handling_split import OUT, partition
from handling_tracks import TIMES
from media_audit import write_json
from torch.nn import functional as F

LABELS = ["other", "carry", "pick_up", "put_down"]
# One four-way head with two pairwise specialists.
GROUPS = [[0, 1, 2, 3], [0, 1], [2, 3]]
VERSION = 1


def distances(point, objects):
    if not objects:
        return np.zeros(0)
    rect = np.asarray(objects)[:, :4]
    gaps = np.maximum(np.maximum(rect[:, :2] - point, point - rect[:, 2:]), 0)
    return np.linalg.norm(gaps, axis=1)


def pose_vector(person, things, shape):
    _, box, score, points = person
    x1, y1, x2, y2 = box
    h = max(y2 - y1, 8.0)
    mid = np.array([(x1 + x2) * 0.5, y1])
    joints = np.asarray(points).reshape(6, 2, 3)
    visible = joints[:, :, 2] >= 0.35
    rel = np.clip((joints[:, :, :2] - mid) / h, -1.5, 1.5) * visible[:, :, None]
    mean = rel.sum(1) / visible.sum(1).clip(min=1)[:, None]
    shoulders, _, wrists, hips, _, _ = mean
    wrist = joints[2, :, :2][visible[2]]
    prox = max(
        [0.0]
        + [
            max([0.0, *(1 - distances(pt, things) / (0.45 * h)).tolist()])
            for pt in wrist
        ]
    )
    attributes = [
        score,
        h / max(shape),
        min((x2 - x1) / h, 2.0),
        (x1 + x2) / 2 / shape[0],
        y2 / shape[1],
        abs(shoulders[0] - hips[0]),
        hips[1] - shoulders[1],
        wrists[1] - hips[1],
        prox,
        visible[2].mean(),
    ]
    return np.r_[attributes, mean.flatten(), visible.mean(1)]


def tracks(obs):
    paths = defaultdict(dict)
    if len(obs["frames"]) != len(TIMES):
        raise ValueError("Wrong sample count")
    for t, (people, objects) in enumerate(obs["frames"]):
        for person in people:
            paths[person[0]][t] = pose_vector(person, objects, obs["shape"])
    result = []
    for key, seq in paths.items():
        if len(seq) < 3 or min(abs(9 - t) for t in seq) > 2:
            continue
        times = sorted(seq)
        known = np.stack([seq[t] for t in times])
        v = np.stack(
            [np.interp(np.arange(len(TIMES)), times, col) for col in known.T], 1
        )
        present = np.isin(np.arange(len(TIMES)), times).astype(float)
        # Preserve visibility and missing detections, along with relative height and displacement.
        v = np.c_[
            v,
            present,
            v[:, 1] / max(0.025, v[:, 1].max()),
            np.abs(np.diff(v[:, 3], prepend=v[0, 3])),
        ]
        early, center, late = v[:6].mean(0), v[6:13].mean(0), v[13:].mean(0)
        movement = np.abs(np.diff(v, axis=0))
        features = np.concatenate(
            [
                v.mean(0),
                center,
                late - early,
                center - (early + late) / 2,
                v.std(0),
                v.max(0) - v.min(0),
                movement.mean(0),
                movement[6:12].mean(0),
            ]
        )
        merit = (
            known[:, 0].mean()
            * np.sqrt(known[:, 1].max())
            * present[6:13].mean()
            * (1 + v[6:13, 8].max() + v[6:13, 5].max() + v[:, 1].std() * 3)
        )
        result.append((float(merit), key, features))
    return sorted(result, key=lambda v: -v[0])


def aggregate(obs):
    found = tracks(obs)
    if not found:
        return np.zeros(31 * 8 * 3)
    features = np.stack([x[2] for x in found])
    weights = np.array([x[0] for x in found])
    return np.concatenate(
        [
            features[0],
            np.average(features, axis=0, weights=weights + 1e-6),
            features.max(0),
        ]
    )


def checked_data(plan, observations):
    if len(plan) != len(observations):
        raise ValueError("Incomplete run")
    owners = {}
    windows = defaultdict(list)
    ids = set()
    for meta, obs in zip(plan, observations, strict=True):
        src = obs["source"]
        if "label" in src or any(meta[k] != src[k] for k in ["recording", "center"]):
            raise ValueError("Metadata mismatch")
        if meta["label"] != SOURCE_LABELS.get(meta["source"]):
            raise ValueError("Bad action mapping")
        if meta.get("range_sha256", src["range_sha256"]) != src["range_sha256"]:
            raise ValueError("Video range changed")
        name = meta["recording"]
        split = meta["split"]
        if split != partition(meta) or split not in ("train", "val", "test"):
            raise ValueError("Split mismatch")
        for unit in (name[:10], name[-4:]):
            if owners.setdefault(unit, split) != split:
                raise ValueError("Camera or date reused across splits")
        if (
            any(abs(src["center"] - c) <= 180 for c in windows[name])
            or src["range_sha256"] in ids
        ):
            raise ValueError("Repeated or overlapping sample")
        windows[name].append(src["center"])
        ids.add(src["range_sha256"])

    # Bind selection to the exact split and source bytes, including test membership.
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def fit(x, y, reg):
    heads = []
    for group in GROUPS:
        select = torch.isin(y, torch.tensor(group))
        xx = x[select]
        labels = y[select]
        if set(labels.tolist()) != set(group):
            raise ValueError("Missing class")
        mu = xx.mean(0)
        scale = xx.std(0).clamp_min(0.025)
        norm = F.normalize(((xx - mu) / scale).clamp(-4, 4))
        target = torch.stack([(labels == c).float() for c in group], 1)
        gram = norm @ norm.T
        coeff = torch.linalg.solve(gram + reg * torch.eye(len(xx)), target)
        heads.append((mu, scale, norm.T @ coeff))
    return heads


def scores(heads, x):
    blocks = []
    for mu, scale, w in heads:
        blocks.append(F.normalize(((x - mu) / scale).clamp(-4, 4), dim=-1) @ w)
    return blocks[0] + 0.35 * torch.cat(blocks[1:], dim=-1)


def measure(z, y, x):
    missing = x.abs().sum(1) == 0
    pred = z.argmax(1).masked_fill(missing, len(LABELS))
    # Final column counts missing tracks as misses, even in model selection.
    matrix = (5 * y + pred).bincount(minlength=20).reshape(4, 5)
    return {
        "correct": int((pred == y).sum()),
        "n": len(y),
        "accuracy": int((pred == y).sum()) / len(y),
        "confusion": matrix.tolist(),
        "loss": float(F.cross_entropy(z * 4, y)),
    }


def train(plan, obs, out):
    fingerprint = checked_data(plan, obs)
    if out.exists():
        raise FileExistsError("Use a fresh model directory")

    def subset(split):
        rows = [(r, o) for r, o in zip(plan, obs, strict=True) if r["split"] == split]
        return torch.tensor(
            np.stack([aggregate(o) for r, o in rows]), dtype=torch.float32
        ), torch.tensor([LABELS.index(r["label"]) for r, o in rows])

    x, y = subset("train")
    val, v = subset("val")
    candidates = []
    for reg in (0.1, 0.5, 2.0, 8.0):
        heads = fit(x, y, reg)
        metrics = measure(scores(heads, val), v, val)
        candidates.append((metrics["correct"], -metrics["loss"], reg, heads, metrics))
    _, _, reg, heads, validation = max(candidates, key=lambda t: t[:2])
    out.mkdir(parents=True)
    checkpoint = out / "handling.pt"
    torch.save(
        {"heads": heads, "labels": LABELS, "version": VERSION, "reg": reg}, checkpoint
    )
    run = {
        "manifest_sha256": fingerprint,
        "torch": str(torch.__version__),
        "numpy": np.__version__,
        "labels": LABELS,
        "training_count": len(y),
        "validation": validation,
        "reg": reg,
        "checkpoint_sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
        "counts": dict(Counter(r["split"] for r in plan)),
    }
    write_json(out / "selection.json", run)
    return run


def evaluate(plan, obs, out):
    fingerprint = checked_data(plan, obs)
    run = json.loads((out / "selection.json").read_text())
    if fingerprint != run["manifest_sha256"]:
        raise ValueError("Manifest changed after validation")
    checkpoint = out / "handling.pt"
    if hashlib.sha256(checkpoint.read_bytes()).hexdigest() != run["checkpoint_sha256"]:
        raise ValueError("Checkpoint changed after validation")
    state = torch.load(checkpoint, weights_only=True, map_location="cpu")
    rows = [(r, o) for r, o in zip(plan, obs, strict=True) if r["split"] == "test"]
    x = torch.tensor(np.stack([aggregate(o) for r, o in rows]), dtype=torch.float32)
    y = torch.tensor([LABELS.index(r["label"]) for r, o in rows])
    z = scores(state["heads"], x)
    if not torch.isfinite(z).all():
        raise ValueError("Non-finite outputs")
    run["test"] = measure(z, y, x)
    run["test"]["no_usable_track"] = int((x.abs().sum(1) == 0).sum())
    run["test"]["cameras"] = sorted({r["recording"][-4:] for r, o in rows})
    write_json(out / "test.json", run)
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--out", default=OUT / "model", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    plan = json.loads((OUT / "plan.json").read_text())
    with gzip.open(OUT / "observations" / "traces.json.gz", "rt") as f:
        obs = json.load(f)
    print((evaluate if args.evaluate else train)(plan, obs, args.out))


if __name__ == "__main__":
    main()
