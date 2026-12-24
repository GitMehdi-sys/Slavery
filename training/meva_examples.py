"""Learn from additional annotated MEVA frames on the four training days."""

import argparse
import json
import subprocess
from pathlib import Path

import cv2
import meva_regions as regions
import meva_stream as ms
import numpy as np
import requests
import torch
from media_audit import sha256_file, write_json
from torch.nn import functional as F

INDEX = Path(__file__).with_suffix(".json")
OUTPUT = Path("training/outputs/meva_examples")
LABELS = regions.LABELS


def crop(row, body):
    # Reproduce the resampling and view scale of the inference-time motion crops.
    l, t, r, b = row["actor"]
    w, h = row["size"]
    x = (l + r) * 640 / w
    y = (t + b) * 360 / h
    side = int(np.clip((b - t) * 720 / h * 1.65, 72, 576))
    x0 = int(np.clip(x - side // 2, 0, 1280 - side))
    y0 = int(np.clip(y - side // 2, 0, 720 - side))
    vf = f"select='eq(n,{row['skip_frames']})',scale=1280:720:flags=area,format=bgr24,crop={side}:{side}:{x0}:{y0}"
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-threads",
        "1",
        "-filter_threads",
        "1",
        "-f",
        "h264",
        "-i",
        "pipe:0",
        "-vf",
        vf,
        "-fps_mode",
        "passthrough",
        "-frames:v",
        "1",
        "-threads",
        "1",
        "-pix_fmt",
        "bgr24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    raw = subprocess.run(
        command, input=ms.unpack_h264(body), stdout=subprocess.PIPE, timeout=60, check=True
    ).stdout
    patch = np.frombuffer(raw, np.uint8).reshape(side, side, 3)
    return cv2.resize(patch, (160, 160), interpolation=cv2.INTER_LINEAR)


@torch.inference_mode()
def encode(net, images):
    rgb = np.stack([cv2.resize(c, (224, 224), interpolation=cv2.INTER_CUBIC)[:, :, ::-1] for c in images])
    x = torch.from_numpy(rgb).permute(0, 3, 1, 2).float() / 255
    mean = torch.tensor([0.48145466, 0.4578275, 0.40821073]).view(3, 1, 1)
    std = torch.tensor([0.26862954, 0.26130258, 0.27577711]).view(3, 1, 1)
    return F.normalize(net.encode_image((x - mean) / std))


def read_examples():
    examples = json.loads(INDEX.read_text())
    train = [r for r in regions.pose.read_index() if r["split"] == "train"]
    recordings = {r["recording"]: r for r in train}
    labels = {r["source_action"]: r["label"] for r in train}
    seen = set()
    for r in examples:
        original = recordings.get(r["recording"])
        if not original or original["etag"] != r["etag"] or original["file_size"] != r["file_size"]:
            raise ValueError("Expected a recording from training")
        if labels.get(r["source_action"]) != r["label"] or r["label"] not in LABELS:
            raise ValueError("Inconsistent source action")
        if not r["event_frames"][0] <= r["frame"] <= r["event_frames"][1]:
            raise ValueError("Frame outside event")
        if r["range_sha256"] in seen:
            raise ValueError("Duplicate frame")
        seen.add(r["range_sha256"])
        if any(
            t["recording"] == r["recording"] and t["first_frame"] <= r["frame"] < t["first_frame"] + 180
            for t in train
        ):
            raise ValueError("Frame overlaps original training window")
    return examples


def reference_features(examples, cache):
    file = cache / "examples.pt"
    if file.exists():
        stored = torch.load(file, weights_only=True, map_location="cpu")
        if stored["index"] != sha256_file(INDEX) or stored["encoder"] != regions.focus.IMAGE_MODEL:
            raise ValueError("Changed example cache")
        return stored["features"]
    net = regions.focus.image_encoder()
    vectors = []
    with requests.Session() as session:
        for j in range(0, len(examples), 8):
            images = [crop(r, ms.fetch_range(r, session)) for r in examples[j : j + 8]]
            vectors.append(encode(net, images))
    x = torch.cat(vectors)
    save_features(x, file)
    return x


def save_features(x, path):
    regions.pose.base.save_checkpoint(
        path, {"index": sha256_file(INDEX), "encoder": regions.focus.IMAGE_MODEL, "features": x}
    )


def expert(x, y):
    mean = x.mean(0)
    z = F.normalize(x - mean)
    counts = y.bincount(minlength=len(LABELS)).float()
    penalty = counts[y] / counts.mean()
    one = F.one_hot(y, len(LABELS)).float()
    coef = torch.linalg.solve(z @ z.T + torch.diag(penalty.clamp_min(0.2) * 1.5), one)
    return mean, z.T @ coef


def responses(model, head, inputs):
    boxes, flow, scene, x = inputs
    raw, regional, change = regions.responses(model, inputs)
    base = regions.candidates(model["weights"], raw, regional, change)[:, model["method"]]
    # A still image can support recognition of a car or a phone. It cannot supply time direction.
    static = regions.standard(regions.predict_head(head, x))
    appearance = regions.standard(regions.predict_head(model["localized"], x))
    activity = regions.standard(regions.predict_head(model["flow"], flow))
    phrases = regions.standard((x - model["ref"]) @ model["text"].T)
    spatial = regions.spatial(model, boxes, scene)
    joint = regions.pool(appearance + activity + phrases + spatial + 2 * static, boxes)
    mean = (static * regions.averaging(boxes).unsqueeze(-1)).sum(1)
    extra = regions.standard(torch.stack([mean, joint, regions.pool(static, boxes)], 1))
    extra = (extra + extra[:, :, regions.INVERSE]) / 2
    return base, extra, change[:, :, 1]


def balance(z):
    """Estimate a class offset on out-of-fold training scores alone."""
    bias = torch.zeros(z.shape[-1])
    for _ in range(15):
        p = (z * 2 + bias).softmax(1)
        bias = 0.97 * bias + 0.45 * torch.log((1 / z.shape[-1]) / p.mean(0))
    return bias / 2


def choose(base, extra, direction, y):
    counts = y.bincount(minlength=len(LABELS))
    best = None
    for view, name in enumerate(["average", "joint", "strongest"]):
        for strength in [0.0, 0.1, 0.25, 0.5]:
            if strength == 0 and view:
                continue
            appearance = base + extra[:, view] * strength
            offset = balance(appearance)
            for weight in [0.0, 0.2, 0.5]:
                for adjust in [0.0, 0.2, 0.4]:
                    z = appearance + direction * weight + offset * adjust
                    correct = z.argmax(1) == y
                    criterion = (int(correct.sum()), float((correct / counts[y]).sum()))
                    if best is None or criterion > best[0]:
                        best = (
                            criterion,
                            {
                                "view": view,
                                "aggregation": name,
                                "appearance": strength,
                                "motion": weight,
                                "bias": offset * adjust,
                            },
                        )
    return best[1]


def combine(params, base, extra, direction):
    return (
        base + extra[:, params["view"]] * params["appearance"] + direction * params["motion"] + params["bias"]
    )


def fit(rows, inputs, text, examples, embeddings):
    if any(r["split"] != "train" for r in rows):
        raise ValueError("Training clips only")
    days = [r["recording"][:10] for r in rows]
    y = torch.tensor([LABELS.index(r["label"]) for r in rows])
    targets = regions.targets(rows, inputs[0])
    example_y = torch.tensor([LABELS.index(r["label"]) for r in examples])
    base, _ = regions.fit(inputs, y, targets, days, text.mean(1))
    held = torch.empty(len(rows), len(LABELS))
    extra = torch.empty(len(rows), 3, len(LABELS))
    direction = torch.empty_like(held)
    for day in sorted(set(days)):
        heldout = torch.tensor([d == day for d in days])
        allowed = torch.tensor([r["recording"][:10] != day for r in examples])
        sub = regions.learn(regions.select(inputs, ~heldout), y[~heldout], targets[~heldout], text.mean(1))
        # Reuse the existing training-only blend and method, refitting each head without this day.
        sub.update(weights=base["weights"], method=base["method"])
        head = expert(embeddings[allowed], example_y[allowed])
        held[heldout], extra[heldout], direction[heldout] = responses(
            sub, head, regions.select(inputs, heldout)
        )
    params = choose(held, extra, direction, y)
    selected = combine(params, held, extra, direction)
    info = {
        "original_correct": int((held.argmax(1) == y).sum()),
        "selected_correct": int((selected.argmax(1) == y).sum()),
        "selection": {k: v.tolist() if torch.is_tensor(v) else v for k, v in params.items()},
    }
    return {"base": base, "head": expert(embeddings, example_y), "params": params}, info


def scores(model, inputs):
    return combine(model["params"], *responses(model["base"], model["head"], inputs))


def train(rows, inputs, text, examples, x, out):
    if out.exists():
        raise FileExistsError("Use a fresh directory")
    if rows != regions.pose.read_index() or examples != read_examples():
        raise ValueError("Unexpected index")
    regions.check_features(inputs, len(rows))
    if x.shape != (len(examples), 512) or not torch.isfinite(x).all():
        raise ValueError("Invalid frame features")
    mask = torch.tensor([r["split"] == "train" for r in rows])
    splits, labels = regions.pose.base.split_rows(rows)
    model, info = fit(splits["train"], regions.select(inputs, mask), text, examples, x)
    info.update(
        labels=labels,
        training_clips=int(mask.sum()),
        extra_frames=len(examples),
        indexes=regions.hashes(),
        examples_sha256=sha256_file(INDEX),
        trainer_sha256=sha256_file(Path(__file__)),
        regions_sha256=sha256_file(Path(regions.__file__)),
    )
    report = regions.results(splits["val"], scores(model, regions.select(inputs, ~mask)))
    out.mkdir(parents=True, exist_ok=False)
    regions.pose.base.save_checkpoint(out / "classifier.pt", {"model": model, "run": info})
    write_json(out / "validation.json", dict(run=info, **report))
    print("Selection", info["original_correct"], info["selected_correct"], info["selection"])
    print("Validation", report["correct"], "of", len(splits["val"]))


def checkpoint(out):
    state = torch.load(out / "classifier.pt", map_location="cpu", weights_only=True)
    run = state["run"]
    if (
        run["labels"] != LABELS
        or run["examples_sha256"] != sha256_file(INDEX)
        or run["indexes"] != regions.hashes()
    ):
        raise ValueError("Unexpected inputs")
    return state["model"]


def evaluate(rows, inputs, out):
    if rows != regions.pose.test_rows():
        raise ValueError("Expected the unchanged test recordings")
    regions.check_features(inputs, len(rows))
    logits = scores(checkpoint(out), inputs)
    report = regions.results(rows, logits)
    required = (6 * len(rows) + 9) // 10
    report.update(
        labels=LABELS,
        checkpoint_sha256=sha256_file(out / "classifier.pt"),
        required_correct_60_percent=required,
        target_met=report["correct"] >= required,
        initial=regions.results(rows[:30], logits[:30])["metrics"],
        reserve=regions.results(rows[30:], logits[30:])["metrics"],
    )
    write_json(out / "test.json", report)
    print("Test", report["correct"], "of", len(rows), report["metrics"]["correct_by_label"])
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output-dir", type=Path, default=OUTPUT)
    p.add_argument("--feature-cache", type=Path, default=Path("training/outputs/region_features"))
    actions = p.add_mutually_exclusive_group()
    actions.add_argument("--predict", type=Path)
    actions.add_argument("--evaluate", action="store_true")
    p.add_argument("--start", type=float, default=0.0)
    args = p.parse_args()
    cv2.setNumThreads(1)
    if not 0 <= args.start < float("inf") or (args.start and not args.predict):
        p.error("Use a nonnegative finite --start with --predict")
    if args.predict:
        model = checkpoint(args.output_dir)
        frames = regions.local(args.predict, args.start)
        inputs = tuple(z[None] for z in regions.encode(regions.focus.image_encoder(), frames))
        pred = scores(model, inputs)[0]
        print(
            json.dumps({LABELS[i]: pred[i].item() for i in pred.argsort(descending=True).tolist()}, indent=2)
        )
        return
    if args.evaluate:
        checkpoint(args.output_dir)
        rows = regions.pose.test_rows()
        inputs, _ = regions.extract(rows, args.feature_cache)
        evaluate(rows, inputs, args.output_dir)
        return
    if args.output_dir.exists():
        p.error("Choose a fresh output directory")
    rows = regions.pose.read_index()
    examples = read_examples()
    inputs, text = regions.extract(rows, args.feature_cache, need_text=True)
    train(rows, inputs, text, examples, reference_features(examples, args.feature_cache), args.output_dir)


if __name__ == "__main__":
    main()
