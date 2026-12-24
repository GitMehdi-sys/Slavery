"""Classify six-second MEVA actions with close and wide views plus motion trajectories."""

import argparse
import itertools
import json
from pathlib import Path

import cv2
import meva_actions as base
import meva_focus as focus
import meva_stream
import numpy as np
import requests
import torch
from media_audit import sha256_file, write_json

ADDITIONS = Path(__file__).with_name("meva_extra.json")
OUTPUT = Path("training/outputs/meva_context_v2")


def trajectory(patch):
    # Track corners across adjoining frame pairs. Horizontal directions depend
    # on the camera, so keep horizontal magnitude and signed vertical motion.
    gray = np.stack([cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in patch])
    result = []
    for first, second in itertools.pairwise(gray):
        diff = cv2.absdiff(first, second)
        moving = (diff > 12).astype(np.uint8)
        points = cv2.goodFeaturesToTrack(first, 100, 0.01, 4, mask=moving)
        flow = np.zeros((1, 2))
        if points is not None:
            nxt, status, err = cv2.calcOpticalFlowPyrLK(
                first, second, points, None, winSize=(13, 13), maxLevel=2
            )
            good = (status[:, 0] == 1) & (err[:, 0] < 32)
            if good.any():
                flow = (nxt - points)[good, 0, :]
        dx, dy = flow.T.clip(-12, 12)
        # Upward and downward flow, motion area and speed per time step.
        result.append(
            [
                moving.mean(),
                diff.mean() / 255,
                np.abs(dx).mean(),
                dy.mean(),
                np.maximum(dy, 0).mean(),
                np.maximum(-dy, 0).mean(),
                np.hypot(dx, dy).mean(),
            ]
        )
    x = np.asarray(result)
    segments = np.stack([part.mean(0) for part in np.array_split(x, 5)])
    return np.vstack([segments, x.mean(0), segments[-2:].mean(0) - segments[:2].mean(0)])


def dynamics(frames):
    tight, wide = focus.crops(frames)
    return torch.tensor(np.stack([trajectory(tight), trajectory(wide)]), dtype=torch.float32).flatten()


def encode(frames, net):
    return dynamics(frames), focus.image_features(net, [focus.crops(frames)[0], frames])


def read_index():
    rows = meva_stream.read_index(base.INDEX)
    extra = meva_stream.read_index(ADDITIONS)
    if any(r["split"] != "train" for r in extra):
        raise ValueError("Extra clips must be training only")
    rows += extra
    base.split_rows(rows)
    return rows


def fit_heads(d, x, y, labels, phrases):
    mu = d.mean(0)
    scale = d.std(0).clamp(min=1e-6)
    norm = ((d - mu) / scale).clamp(-4, 4)
    return {
        "mu": mu,
        "scale": scale,
        "heads": focus.fit(norm, x, y, labels),
        "text": (x.mean((0, 1, 2)), phrases),
    }


def components(model, d, x):
    norm = ((d - model["mu"]) / model["scale"]).clamp(-4, 4)
    return focus.components(model["heads"], norm, x, model["text"])


def rank(model, d, x):
    return (components(model, d, x) * model["weights"][:, None]).sum(1)


def fit(d, x, labels, y, phrases):
    # Global hyperparameters selected on the 20 development windows. Never
    # estimate a score from those windows as if they were independent tests.
    model = fit_heads(d, x, y, labels, phrases)
    model["weights"] = torch.tensor([0.5, 0.0, 0.25, 0.0, 0.25])
    return model


def train(rows, d, x, phrases, output):
    if rows != read_index():
        raise ValueError("Clip order does not match the verified indexes")
    splits, labels = base.split_rows(rows)
    if labels != sorted(focus.PROMPTS):
        raise ValueError("Expected the ten MEVA actions")
    if (
        d.shape != (len(rows), 98)
        or x.shape != (len(rows), 2, 5, 512)
        or phrases.shape != (len(labels), 3, 512)
    ):
        raise ValueError("Unexpected feature dimensions")
    if not all(torch.isfinite(a).all() for a in (d, x, phrases)):
        raise ValueError("Non-finite features")
    mask = torch.tensor([r["split"] == "train" for r in rows])
    days = [r["recording"][:10] for r in splits["train"]]
    if set(days).intersection(r["recording"][:10] for r in splits["val"]):
        raise ValueError("Overlapping train and validation days")
    y = torch.tensor([labels.index(r["label"]) for r in rows])
    model = fit(d[mask], x[mask], labels, y[mask], phrases)
    predicted = rank(model, d[~mask], x[~mask]).argmax(1)
    metrics = base.metrics(predicted, y[~mask], labels)
    names = ["flow", "appearance", "direction", "midpoint", "text"]
    run = {
        "labels": labels,
        "encoder": focus.IMAGE_MODEL,
        "torch": str(torch.__version__),
        "manifest_sha256": sha256_file(base.INDEX),
        "extra_sha256": sha256_file(ADDITIONS),
        "trainer_sha256": sha256_file(Path(__file__)),
        "features_sha256": sha256_file(Path(focus.__file__)),
        "weights": dict(zip(names, model["weights"].tolist(), strict=True)),
        "selection": "Quarter-step mixture weights and crop choices selected on 20 validation clips",
        "training_count": len(days),
        "training_days": sorted(set(days)),
        "validation_count": len(splits["val"]),
        "training_per_class": dict(zip(labels, y[mask].bincount().tolist(), strict=True)),
    }
    predictions = [
        {
            "example": i,
            "recording": row["recording"],
            "first_frame": row["first_frame"],
            "expected": row["label"],
            "predicted": labels[k],
        }
        for i, (row, k) in enumerate(zip(splits["val"], predicted.tolist(), strict=True))
    ]
    output.mkdir(parents=True, exist_ok=False)
    base.save_checkpoint(output / "classifier.pt", {"run": run, "model": model})
    write_json(output / "validation.json", {"run": run, "validation": metrics, "predictions": predictions})
    print(json.dumps(metrics))
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--example", type=int)
    source.add_argument("--predict", type=Path)
    parser.add_argument("--start", type=float, default=0)
    args = parser.parse_args()
    if not 0 <= args.start < float("inf") or (args.start and not args.predict):
        parser.error("Specify --predict and a nonnegative finite start time")
    cv2.setNumThreads(1)
    if args.predict or args.example is not None:
        saved = torch.load(args.output_dir / "classifier.pt", map_location="cpu", weights_only=True)
        run = saved["run"]
        if run["encoder"] != focus.IMAGE_MODEL:
            raise ValueError("Incompatible image encoder")
        info = {"experimental": True}
        if args.predict:
            frames = focus.local_clip(args.predict, args.start)
        else:
            if run["manifest_sha256"] != sha256_file(base.INDEX):
                raise ValueError("Validation index changed")
            splits, _ = base.split_rows(meva_stream.read_index(base.INDEX))
            if not 0 <= args.example < len(splits["val"]):
                parser.error("Invalid example index")
            row = splits["val"][args.example]
            info.update(expected=row["label"], recording=row["recording"])
            with requests.Session() as session:
                frames = focus.stream(row, session)
        d, x = encode(frames, focus.image_encoder())
        scores = rank(saved["model"], d[None], x[None])[0]
        info["scores"] = {
            run["labels"][i]: scores[i].item() for i in scores.argsort(descending=True).tolist()
        }
        print(json.dumps(info, indent=2))
        return
    if args.output_dir.exists():
        parser.error("Use a fresh output directory to preserve the existing run")
    rows = read_index()
    _, labels = base.split_rows(rows)
    net = focus.image_encoder()
    feats = []
    with requests.Session() as session:
        for i, row in enumerate(rows, 1):
            feats.append(encode(focus.stream(row, session), net))
            print(f"Encoded {i}/{len(rows)}", flush=True)
    d, x = map(torch.stack, zip(*feats, strict=True))
    train(rows, d, x, focus.text_features(net, labels), args.output_dir)


if __name__ == "__main__":
    main()
