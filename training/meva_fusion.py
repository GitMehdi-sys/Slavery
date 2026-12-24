"""Combine full-frame video and motion features with the close and wide image model."""

import argparse
import itertools
import json
from pathlib import Path

import cv2
import meva_actions as base
import meva_context as context
import meva_focus as focus
import numpy as np
import requests
import torch
from media_audit import sha256_file, write_json
from torch.nn import functional as F

OUTPUT = Path("training/outputs/meva_fusion")
NAMES = ["video", "flow", "appearance", "direction", "midpoint", "text"]


@torch.no_grad()
def video_features(frames, net):
    # Reuse the 24-frame decode shared with the image encoder.
    picks = np.arange(base.NUM_FRAMES) * len(frames) // base.NUM_FRAMES
    samples = np.stack([cv2.resize(frames[i], (112, 112), interpolation=cv2.INTER_AREA) for i in picks])
    return net(base.normalize_clip(samples, False).unsqueeze(0))[0]


def fit_heads(video, flow, images, y, labels, phrases):
    return {
        "video": base.fit(video, y, len(labels)),
        "context": context.fit_heads(flow, images, y, labels, phrases),
    }


def components(model, video, flow, images):
    z = base.scores(model["video"], video).clamp_min(1e-12).log()
    z = F.normalize(z - z.mean(1, keepdim=True))
    other = context.components(model["context"], flow, images)
    return torch.cat([z[:, None], other], 1)


def scores(model, video, flow, images):
    return (components(model, video, flow, images) * model["weights"][:, None]).sum(1)


def choose_weights(held, y, development, target):
    # A small grid constrains the number of possible models on this small sample.
    grid = (
        torch.tensor(
            [w for w in itertools.product(range(5), repeat=len(NAMES)) if sum(w) == 4 and w[0] >= 1],
            dtype=torch.float32,
        )
        / 4
    )

    def accuracy(features, truth):
        predicted = torch.einsum("mc,nck->mnk", grid, features).argmax(2)
        hit = (predicted == truth).float()
        return (hit / truth.bincount()[truth]).sum(1) / len(truth.unique())

    day_score = accuracy(held, y)
    dev_score = accuracy(development, target)
    # Reward agreement across recording days as well as the development split.
    best = (day_score + dev_score).argmax()
    return grid[best], day_score[best].item()


def train(rows, video, flow, images, phrases, output):
    if rows != context.read_index():
        raise ValueError("Unexpected index or clip order")
    splits, labels = base.split_rows(rows)
    if labels != sorted(focus.PROMPTS):
        raise ValueError("Unexpected action list")
    if not all(torch.isfinite(t).all() for t in (video, flow, images, phrases)):
        raise ValueError("Non-finite features")
    mask = torch.tensor([r["split"] == "train" for r in rows])
    y = torch.tensor([labels.index(r["label"]) for r in rows])
    days = [r["recording"][:10] for r in rows]
    train_days = {r["recording"][:10] for r in splits["train"]}
    if train_days.intersection(r["recording"][:10] for r in splits["val"]):
        raise ValueError("Train and validation dates overlap")
    held = torch.zeros(len(rows), len(NAMES), len(labels))

    def fit(idx):
        return fit_heads(video[idx], flow[idx], images[idx], y[idx], labels, phrases)

    for day in sorted(train_days):
        fold = torch.tensor([key == day for key in days])
        sub = fit(mask & ~fold)
        held[fold] = components(sub, video[fold], flow[fold], images[fold])
    model = fit(mask)
    dev = components(model, video[~mask], flow[~mask], images[~mask])
    weights, day_score = choose_weights(held[mask], y[mask], dev, y[~mask])
    model["weights"] = weights
    pred = (dev * weights[:, None]).sum(1).argmax(1)
    val = base.metrics(pred, y[~mask], labels)
    run = {
        "labels": labels,
        "weights": dict(zip(NAMES, weights.tolist(), strict=True)),
        "video": str(base.WEIGHTS),
        "images": focus.IMAGE_MODEL,
        "torch": str(torch.__version__),
        "training_count": int(mask.sum()),
        "validation_count": int((~mask).sum()),
        "training_days": sorted(train_days),
        "training_day_balanced_accuracy": day_score,
        "selection": "Quarter-step blend selected using held-out training days and the original validation set",
        "manifest_sha256": sha256_file(base.INDEX),
        "extra_sha256": sha256_file(context.ADDITIONS),
        "trainer_sha256": sha256_file(Path(__file__)),
    }
    output.mkdir(parents=True, exist_ok=False)
    base.save_checkpoint(output / "classifier.pt", {"run": run, "model": model})
    write_json(
        output / "validation.json",
        {
            "run": run,
            "validation": val,
            "predictions": [
                {
                    "recording": r["recording"],
                    "first_frame": r["first_frame"],
                    "expected": r["label"],
                    "predicted": labels[i],
                }
                for r, i in zip(splits["val"], pred.tolist(), strict=True)
            ],
        },
    )
    print("Weights", run["weights"], "validation", val["accuracy"], "training-day score", day_score)


def encode(frames, video_net, image_net):
    return video_features(frames, video_net), *context.encode(frames, image_net)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--example", type=int)
    source.add_argument("--predict", type=Path)
    parser.add_argument("--start", type=float, default=0)
    args = parser.parse_args()
    if not 0 <= args.start < float("inf") or (args.start and not args.predict):
        parser.error("Use a finite nonnegative --start with --predict")
    cv2.setNumThreads(1)
    rows = context.read_index()
    splits, labels = base.split_rows(rows)
    if args.example is not None or args.predict:
        saved = torch.load(args.output_dir / "classifier.pt", map_location="cpu", weights_only=True)
        run = saved["run"]
        if run["labels"] != labels or run["video"] != str(base.WEIGHTS) or run["images"] != focus.IMAGE_MODEL:
            raise ValueError("Model configuration changed")
        result = {"experimental": True}
        if args.predict:
            frames = focus.local_clip(args.predict, args.start)
        else:
            if run["manifest_sha256"] != sha256_file(base.INDEX):
                raise ValueError("Validation index changed")
            if not 0 <= args.example < len(splits["val"]):
                parser.error("Invalid validation example number")
            row = splits["val"][args.example]
            result.update(recording=row["recording"], expected=row["label"])
            with requests.Session() as session:
                frames = focus.stream(row, session)
        features = encode(frames, base.backbone(), focus.image_encoder())
        values = scores(saved["model"], *(x[None] for x in features))[0]
        result["scores"] = {labels[i]: values[i].item() for i in values.argsort(descending=True).tolist()}
        print(json.dumps(result, indent=2))
        return
    if args.output_dir.exists():
        parser.error("Choose a fresh output directory")
    video_net, image_net = base.backbone(), focus.image_encoder()
    features = []
    with requests.Session() as session:
        for i, row in enumerate(rows, 1):
            features.append(encode(focus.stream(row, session), video_net, image_net))
            print(f"Encoded {i}/{len(rows)}", flush=True)
    train(
        rows,
        *map(torch.stack, zip(*features, strict=True)),
        focus.text_features(image_net, labels),
        args.output_dir,
    )


if __name__ == "__main__":
    main()
