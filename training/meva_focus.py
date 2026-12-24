"""Fit a motion-focused classifier using fixed video and image encoders."""

import argparse
import json
from pathlib import Path

import cv2
import meva_actions as base
import meva_stream
import numpy as np
import requests
import torch
from media_audit import sha256_file, write_json
from torch.nn import functional as F

OUTPUT = Path("training/outputs/meva_focus")
IMAGE_MODEL = "ViT-B/32"


def prepare(frames):
    return np.stack([cv2.resize(f, (448, 252), interpolation=cv2.INTER_AREA) for f in frames])


def crops(frames):
    """Locate motion near the middle of the six-second window without using annotations."""
    gray = np.stack([cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) for frame in frames[4:21:2]]).astype(np.float32)
    diff = np.abs(np.diff(gray, axis=0))
    motion = (np.clip(diff - 9, 0, 50) * np.array([1, 2, 3, 4, 4, 3, 2, 1], np.float32)[:, None, None]).sum(0)
    h, w = motion.shape
    focus = cv2.GaussianBlur(motion, (0, 0), 18, borderType=cv2.BORDER_CONSTANT)
    y, x = np.unravel_index(focus.argmax(), focus.shape)
    if not focus[y, x]:
        x, y = w // 2, h // 2
    patches = []
    for side in [96, 176]:
        left, top = max(0, min(x - side // 2, w - side)), max(0, min(y - side // 2, h - side))
        patches.append(frames[:, top : top + side, left : left + side])
    return patches


def image_encoder():
    import clip

    net, _ = clip.load(IMAGE_MODEL, device="cpu", jit=False)
    return net.eval().requires_grad_(False)


@torch.inference_mode()
def image_features(net, patches):
    images = np.stack(
        [
            cv2.resize(p[i], (224, 224), interpolation=cv2.INTER_CUBIC)
            for p in patches
            for i in [3, 8, 12, 16, 21]
        ]
    )
    x = torch.from_numpy(images).permute(0, 3, 1, 2).float() / 255
    mean = torch.tensor([0.48145466, 0.4578275, 0.40821073]).view(3, 1, 1)
    std = torch.tensor([0.26862954, 0.26130258, 0.27577711]).view(3, 1, 1)
    return F.normalize(net.encode_image((x - mean) / std)).reshape(2, 5, -1)


@torch.inference_mode()
def motion_features(net, patches):
    batch = []
    for patch in patches:
        frames = np.stack([cv2.resize(f, (112, 112), interpolation=cv2.INTER_AREA) for f in patch[4:20]])
        batch.append(base.normalize_clip(frames, False))
    return net(torch.stack(batch))


PROMPTS = {
    "enter_vehicle": (
        "a person next to a parked car",
        "a person getting into a car through the open door",
        "a parked car with no one outside",
    ),
    "exit_vehicle": (
        "a parked car with no one outside",
        "a person getting out of a vehicle",
        "a person walking away from a parked car",
    ),
    "heavy_carry": (
        "a person carrying a large object",
        "people carrying a bulky heavy object with both hands",
        "people walking carrying a heavy load",
    ),
    "open_facility_door": (
        "a person approaching a building entrance",
        "a person opening a building door",
        "a doorway into a building",
    ),
    "pick_up_object": (
        "a person standing beside an object",
        "a person bending down to pick something up",
        "a person standing holding an object",
    ),
    "set_down_object": (
        "a person holding an object",
        "a person bending over placing an object down",
        "a person standing next to an object",
    ),
    "sit_down": ("a person standing next to a chair", "a person sitting down", "a person seated in a chair"),
    "stand_up": (
        "a person sitting on a chair",
        "a person standing up from a seat",
        "a person standing upright",
    ),
    "talk_on_phone": (
        "a person with a hand to their ear",
        "a person talking on the phone",
        "a person holding a phone to their ear",
    ),
    "text_on_phone": (
        "a person looking down at their hands",
        "a person typing on a smartphone",
        "a person looking down at a cell phone",
    ),
}


@torch.inference_mode()
def text_features(net, labels):
    import clip

    prompts = ["a security camera photo of " + p for label in labels for p in PROMPTS[label]]
    return F.normalize(net.encode_text(clip.tokenize(prompts))).reshape(len(labels), 3, -1)


def descriptors(motion, images):
    # Separate static appearance from changes over time. Preserve the order of motion.
    early, mid, late = images[:, :, :2].mean(2), images[:, :, 2], images[:, :, 3:].mean(2)
    return [
        motion.flatten(1),
        images.mean(2).flatten(1),
        (late - early).flatten(1),
        (mid - (early + late) * 0.5).flatten(1),
    ]


def ridge(x, y, n):
    # Dual ridge regression on centered unit vectors, with equal influence per action.
    mean = x.mean(0)
    z = F.normalize(x - mean)
    target = F.one_hot(y, n).float()
    penalty = torch.diag(y.bincount(minlength=n)[y].float() / 4)
    coef = torch.linalg.solve(z @ z.T + penalty, target)
    return {"center": mean, "weight": z.T @ coef}


def fit(motion, images, y, labels):
    parts = descriptors(motion, images)
    heads = []
    for i, features in enumerate(parts):
        target = y
        if i == 2:
            # Reverse only the appearance difference for actions with a clear inverse.
            inverse = {
                "enter_vehicle": "exit_vehicle",
                "sit_down": "stand_up",
                "pick_up_object": "set_down_object",
            }
            inverse.update({v: k for k, v in inverse.items()})
            lookup = torch.tensor([labels.index(inverse[k]) if k in inverse else -1 for k in labels])
            rev = lookup[y]
            features = torch.cat((features, -features[rev >= 0]))
            target = torch.cat((y, rev[rev >= 0]))
        heads.append(ridge(features, target, len(labels)))
    return heads


def components(heads, motion, images, text):
    parts = descriptors(motion, images)
    scores = [F.normalize(x - h["center"]) @ h["weight"] for h, x in zip(heads, parts, strict=True)]
    # Remove clip-wide biases using a reference estimated from training images only.
    ref, phrases = text
    phases = torch.stack((images[:, :, :2].mean(2), images[:, :, 1:4].mean(2), images[:, :, 3:].mean(2)), 2)
    semantic = torch.einsum("bspd,cpd->bc", phases - ref, phrases)
    scores.append(semantic)
    scores = torch.stack(scores, 1)
    return F.normalize(scores - scores.mean(2, keepdim=True), dim=2)


def fit_model(motion, images, labels, y, days, phrases):
    # Each training day is predicted by a classifier fitted to the other days.
    held = torch.empty(len(y), 5, len(labels))
    for day in sorted(set(days)):
        val = torch.tensor([d == day for d in days])
        heads = fit(motion[~val], images[~val], y[~val], labels)
        held[val] = components(heads, motion[val], images[val], (images[~val].mean((0, 1, 2)), phrases))
    # Give more weight to components aligned with the correct class on unseen training days.
    margin = held.gather(2, y[:, None, None].expand(-1, 5, 1)).squeeze(-1).mean(0)
    weights = (margin * 5).softmax(0)
    print("Training-day alignment scores", margin.tolist(), flush=True)
    return {
        "heads": fit(motion, images, y, labels),
        "weights": weights,
        "text": (images.mean((0, 1, 2)), phrases),
        "cv_margin": margin,
    }


def rank(model, motion, images):
    parts = components(model["heads"], motion, images, model["text"])
    return (model["weights"][:, None] * parts).sum(1)


def train(rows, motion, images, phrases, output):
    splits, labels = base.split_rows(rows)
    if rows != meva_stream.read_index(base.INDEX):
        raise ValueError("Feature order must match the saved index")
    if sorted(PROMPTS) != labels:
        raise ValueError("Ten MEVA actions required")
    if (
        motion.shape != (len(rows), 2, 512)
        or images.shape != (len(rows), 2, 5, 512)
        or phrases.shape != (len(labels), 3, 512)
    ):
        raise ValueError("Unexpected feature dimensions")
    if not all(torch.isfinite(t).all() for t in (motion, images, phrases)):
        raise ValueError("Non-finite features")
    days = [r["recording"][:10] for r in splits["train"]]
    if set(days).intersection(r["recording"][:10] for r in splits["val"]):
        raise ValueError("Overlapping train and validation days")
    mask = torch.tensor([r["split"] == "train" for r in rows])
    y = torch.tensor([labels.index(r["label"]) for r in rows])
    model = fit_model(motion[mask], images[mask], labels, y[mask], days, phrases)
    results = rank(model, motion[~mask], images[~mask])
    validation = base.metrics(results.argmax(1), y[~mask], labels)
    names = ["motion", "appearance", "direction", "midpoint", "text"]
    run = {
        "labels": labels,
        "manifest_sha256": sha256_file(base.INDEX),
        "trainer_sha256": sha256_file(Path(__file__)),
        "weights": dict(zip(names, model["weights"].tolist(), strict=True)),
        "training_day_alignment": dict(zip(names, model["cv_margin"].tolist(), strict=True)),
        "training_days": sorted(set(days)),
        "training_count": len(days),
        "validation_count": len(splits["val"]),
        "vision": IMAGE_MODEL,
        "video": str(base.WEIGHTS),
    }
    output.mkdir(parents=True, exist_ok=False)
    base.save_checkpoint(output / "classifier.pt", {"run": run, "model": model})
    predictions = [
        {
            "example": i,
            "recording": r["recording"],
            "first_frame": r["first_frame"],
            "expected": r["label"],
            "predicted": labels[z.argmax().item()],
        }
        for i, (r, z) in enumerate(zip(splits["val"], results, strict=True))
    ]
    write_json(output / "validation.json", {"run": run, "validation": validation, "predictions": predictions})
    print(json.dumps(validation))
    return validation


def stream(row, session):
    return prepare(meva_stream.read_frames(row, 24, 448, session))


def local_clip(video, start):
    cap = cv2.VideoCapture(str(video))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not 0 < fps < float("inf"):
            raise ValueError("Cannot open video or determine frame rate")
        frames = []
        for seconds in start + np.arange(24) * 0.25:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, int(seconds * fps)):
                raise ValueError("Cannot seek video")
            ok, frame = cap.read()
            if not ok:
                raise ValueError("Video must contain the requested six-second window")
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            frames.append(cv2.resize(rgb, (448, 448), interpolation=cv2.INTER_AREA))
        return prepare(frames)
    finally:
        cap.release()


def encode(frames, video_net, image_net):
    patches = crops(frames)
    return motion_features(video_net, patches), image_features(image_net, patches)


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
        if run["vision"] != IMAGE_MODEL or run["video"] != str(base.WEIGHTS):
            raise ValueError("Incompatible encoders")
        info = {"experimental": True}
        if args.predict:
            frames = local_clip(args.predict, args.start)
        else:
            if run["manifest_sha256"] != sha256_file(base.INDEX):
                raise ValueError("Validation index changed")
            splits, _ = base.split_rows(meva_stream.read_index(base.INDEX))
            if not 0 <= args.example < len(splits["val"]):
                parser.error("Invalid example index")
            row = splits["val"][args.example]
            info.update(expected=row["label"], recording=row["recording"])
            with requests.Session() as session:
                frames = stream(row, session)
        motion, images = encode(frames, base.backbone(), image_encoder())
        scores = rank(saved["model"], motion[None], images[None])[0]
        info["scores"] = {
            run["labels"][i]: scores[i].item() for i in scores.argsort(descending=True).tolist()
        }
        print(json.dumps(info, indent=2))
        return
    if args.output_dir.exists():
        parser.error("Use a fresh output directory to preserve the existing run")
    rows = meva_stream.read_index(base.INDEX)
    _, labels = base.split_rows(rows)
    video_net, image_net = base.backbone(), image_encoder()
    feats = []
    with requests.Session() as session:
        for i, row in enumerate(rows, 1):
            feats.append(encode(stream(row, session), video_net, image_net))
            print(f"Encoded {i}/{len(rows)}", flush=True)
    motion, images = map(torch.stack, zip(*feats, strict=True))
    train(rows, motion, images, text_features(image_net, labels), args.output_dir)


if __name__ == "__main__":
    main()
