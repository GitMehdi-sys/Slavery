"""Learn local motion from additional 2.4-second MEVA windows."""

import argparse
import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

import cv2
import meva_examples as examples
import meva_regions as regions
import meva_stream
import numpy as np
import requests
import torch
from media_audit import sha256_file, write_json
from torch.nn import functional as F

INDEX = Path(__file__).with_suffix(".json")
LABELS = regions.LABELS
OUTPUT = Path("training/outputs/meva_motion_examples")


def features(row, body):
    start = row["skip_frames"]
    select = "+".join(f"eq(n,{start + i * 12})" for i in range(7))
    l, t, r, b = row["actor"]
    w, h = row["size"]
    x = (l + r) * 640 / w
    y = (t + b) * 360 / h
    # Match the size range and quantized scales of the motion proposals.
    height = np.clip((b - t) * 720 / h, 40, 400)
    side = int(np.clip(72 * 2 ** round(np.log2(height * 1.6 / 72)), 72, 576))
    x0 = int(np.clip(x - side // 2, 0, 1280 - side))
    y0 = int(np.clip(y - side // 2, 0, 720 - side))
    vf = f"select='{select}',scale=1280:720:flags=area,format=bgr24,crop={side}:{side}:{x0}:{y0}"
    cmd = [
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
        "7",
        "-threads",
        "1",
        "-pix_fmt",
        "bgr24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    raw = subprocess.run(
        cmd, input=meva_stream.unpack_h264(body), stdout=subprocess.PIPE, timeout=60, check=True
    ).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(7, side, side, 3)
    patch = np.stack([cv2.resize(f, (160, 160), interpolation=cv2.INTER_LINEAR) for f in frames])
    # Use only the center six differences. Padding provides the expected layout.
    padded = patch[[0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 6, 6, 6]]
    return torch.from_numpy(regions.movement(padded))


def center(flow):
    """Use only the same six changes around the action in both short and long clips."""
    bins = flow[..., 24:72]
    grid = flow[..., 160:288]
    return torch.cat([bins, grid], -1)


def fit_extra(flow, y):
    inv = torch.tensor(regions.INVERSE)[y]
    paired = inv != y
    z = center(flow)
    rev = center(regions.reverse(flow))
    training = torch.cat([z, rev[paired]])
    labels = torch.cat([y, inv[paired]])
    head = examples.expert(training, labels)
    # Separate direction from the static surroundings for each inverse pair.
    dirs = []
    for a, b in enumerate(regions.INVERSE):
        if a >= b:
            continue
        pick = (y == a) | (y == b)
        diff = F.normalize((z - rev)[pick])
        sign = torch.where(y[pick] == a, 1.0, -1.0)
        coef = torch.linalg.solve(diff @ diff.T + torch.eye(len(sign)) * 2, sign)
        dirs.append((a, b, F.normalize(diff.T @ coef, dim=0)))
    return head, dirs


def options(base, extra, inputs):
    b, flow, scene, x = inputs
    head, dirs = extra
    z = center(flow)
    motion = regions.standard(regions.predict_head(head, z))
    raw, regional, change = regions.responses(base, inputs)
    orig = regions.candidates(base["weights"], raw, regional, change)[:, base["method"]]
    static = regions.standard(regions.predict_head(base["localized"], x))
    semantic = regions.standard((x - base["ref"]) @ base["text"].T)
    loc = regions.spatial(base, b, scene)
    action = regions.standard(regions.predict_head(base["flow"], flow))
    joint = static + semantic + loc + action
    change_vector = F.normalize(z - center(regions.reverse(flow)), dim=-1)
    prior = regions.averaging(b).clamp_min(0.001).log()
    direction = torch.zeros_like(orig)
    for a, c, weight in dirs:
        score = (joint[:, :, a] + joint[:, :, c] + prior) * 0.5
        prob = score.masked_fill(~regions.valid(b), -1e5).softmax(1)
        signal = ((change_vector @ weight) * prob).sum(1) * 4
        direction[:, a] = signal
        direction[:, c] = -signal
    local = regions.standard(regions.pool(joint + motion, b))
    pooled = regions.standard(regions.pool(motion, b))
    return orig, local, pooled, direction, change[:, :, 1]


def read_index():
    still = examples.read_examples()
    short = json.loads(INDEX.read_text())
    ids = set()
    rows = []
    for record in short:
        i = record["id"]
        if (
            i in ids
            or not 0 <= i < len(still)
            or set(record) != {"id", "length", "offset", "skip_frames", "range_sha256"}
        ):
            raise ValueError("Malformed motion index")
        ids.add(i)
        r = {**still[i], **record}
        if r["frame"] < 36 or r["offset"] + r["length"] > r["file_size"]:
            raise ValueError("Invalid motion range")
        rows.append(r)
    return rows


def get_motion(rows, cache):
    path = cache / "motion_examples.pt"
    hashes = [sha256_file(x) for x in (INDEX, examples.INDEX)]
    if path.exists():
        saved = torch.load(path, map_location="cpu", weights_only=True)
        if saved["hashes"] != hashes:
            raise ValueError("Motion index changed")
        return saved["data"]
    # Persist each feature as it finishes, so a restart never loses the entire run.
    parts = cache / ("motion_" + "_".join(hashes))
    parts.mkdir(exist_ok=True, parents=True)
    decoder_slots = threading.BoundedSemaphore(2)
    local = threading.local()
    with ExitStack() as sessions:

        def one(row):
            part = parts / (row["range_sha256"] + ".pt")
            if part.exists():
                return torch.load(part, weights_only=True, map_location="cpu")
            if not hasattr(local, "session"):
                local.session = sessions.enter_context(requests.Session())
            body = meva_stream.fetch_range(row, local.session)
            with decoder_slots:
                result = features(row, body)
            regions.pose.base.save_checkpoint(part, result)
            return result

        with ThreadPoolExecutor(max_workers=5) as pool:
            vectors = []
            for i, vector in enumerate(pool.map(one, rows), 1):
                vectors.append(vector)
                if i % 20 == 0 or i == len(rows):
                    print("Motion", i, "of", len(rows), flush=True)
        data = torch.stack(vectors)
    if data.shape != (len(rows), 352) or not torch.isfinite(data).all():
        raise ValueError("Invalid motion features")
    regions.pose.base.save_checkpoint(path, {"hashes": hashes, "data": data})
    return data


def variants(original, local, pooled, direction, combined):
    return torch.stack(
        [
            original,
            local,
            pooled,
            direction,
            (pooled + direction) / 2,
            (local + direction) / 2,
            (combined + direction) / 2,
        ],
        1,
    )


def select(parts, y):
    best = None
    for view in range(1, parts.shape[1]):
        for weight in [0.0, 0.1, 0.2, 0.35, 0.5]:
            logits = parts[:, 0] + weight * parts[:, view]
            hits = logits.argmax(1) == y
            criterion = (int(hits.sum()), float((hits / y.bincount()[y]).sum()))
            if best is None or criterion > best[0]:
                best = criterion, view, weight
    return best[1:]


def fit(train, inputs, text, rows, flow):
    if any(r["split"] != "train" for r in train) or not {r["recording"] for r in rows}.issubset(
        r["recording"] for r in train
    ):
        raise ValueError("Expected training recordings")
    days = [r["recording"][:10] for r in train]
    y = torch.tensor([LABELS.index(r["label"]) for r in train])
    extra_y = torch.tensor([LABELS.index(r["label"]) for r in rows])
    cost = regions.targets(train, inputs[0])
    base, _ = regions.fit(inputs, y, cost, days, text.mean(1))
    held = torch.empty(len(train), 7, len(LABELS))
    for day in sorted(set(days)):
        val = torch.tensor([d == day for d in days])
        use = torch.tensor([r["recording"][:10] != day for r in rows])
        sub = regions.learn(regions.select(inputs, ~val), y[~val], cost[~val], text.mean(1))
        sub.update(weights=base["weights"], method=base["method"])
        head = fit_extra(flow[use], extra_y[use])
        held[val] = variants(*options(sub, head, regions.select(inputs, val)))
    view, weight = select(held, y)
    info = {
        "baseline_correct": int((held[:, 0].argmax(1) == y).sum()),
        "selection_correct": int(((held[:, 0] + weight * held[:, view]).argmax(1) == y).sum()),
        "view": view,
        "weight": weight,
    }
    model = {"base": base, "extra": fit_extra(flow, extra_y), "view": view, "weight": weight}
    return model, info


def scores(model, inputs):
    parts = variants(*options(model["base"], model["extra"], inputs))
    return parts[:, 0] + model["weight"] * parts[:, model["view"]]


def train(clips, inputs, text, rows, flow, out):
    if out.exists():
        raise FileExistsError("Use a fresh directory")
    if clips != regions.pose.read_index() or rows != read_index():
        raise ValueError("Unexpected rows")
    regions.check_features(inputs, len(clips))
    if flow.shape != (len(rows), 352) or not torch.isfinite(flow).all():
        raise ValueError("Invalid features")
    mask = torch.tensor([r["split"] == "train" for r in clips])
    splits, _ = regions.pose.base.split_rows(clips)
    model, info = fit(splits["train"], regions.select(inputs, mask), text, rows, flow)
    info.update(
        labels=LABELS,
        training_clips=int(mask.sum()),
        extra_sequences=len(rows),
        indexes=regions.hashes(),
        examples_sha256=sha256_file(examples.INDEX),
        motion_sha256=sha256_file(INDEX),
        trainer_sha256=sha256_file(Path(__file__)),
    )
    dev = regions.select(inputs, ~mask)
    report = regions.results(splits["val"], scores(model, dev))
    info["baseline_validation_correct"] = regions.results(splits["val"], regions.scores(model["base"], dev))[
        "correct"
    ]
    out.mkdir(parents=True, exist_ok=False)
    regions.pose.base.save_checkpoint(out / "classifier.pt", {"model": model, "run": info})
    write_json(out / "validation.json", dict(run=info, **report))
    print(
        "Training folds",
        info["baseline_correct"],
        info["selection_correct"],
        "validation",
        info["baseline_validation_correct"],
        report["correct"],
    )
    return report


def checkpoint(out):
    saved = torch.load(out / "classifier.pt", map_location="cpu", weights_only=True)
    run = saved["run"]
    if (
        run["labels"] != LABELS
        or run["indexes"] != regions.hashes()
        or run["examples_sha256"] != sha256_file(examples.INDEX)
        or run["motion_sha256"] != sha256_file(INDEX)
    ):
        raise ValueError("Changed model inputs")
    return saved["model"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--feature-cache", type=Path, default=Path("training/outputs/region_features"))
    p.add_argument("--output-dir", type=Path, default=OUTPUT)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--predict", type=Path)
    action.add_argument("--evaluate", action="store_true")
    p.add_argument("--start", type=float, default=0.0)
    args = p.parse_args()
    if not 0 <= args.start < float("inf") or (args.start and not args.predict):
        p.error("Use a finite nonnegative --start with --predict")
    cv2.setNumThreads(1)
    if args.predict:
        model = checkpoint(args.output_dir)
        frames = regions.local(args.predict, args.start)
        inputs = tuple(z[None] for z in regions.encode(regions.focus.image_encoder(), frames))
        pred = scores(model, inputs)[0]
        print(
            json.dumps({LABELS[i]: pred[i].item() for i in pred.argsort(descending=True).tolist()}, indent=2)
        )
    elif args.evaluate:
        model = checkpoint(args.output_dir)
        test = regions.pose.test_rows()
        inputs, _ = regions.extract(test, args.feature_cache)
        report = regions.results(test, scores(model, inputs))
        required = (6 * len(test) + 9) // 10
        report.update(
            required_correct_60_percent=required,
            target_met=report["correct"] >= required,
            checkpoint_sha256=sha256_file(args.output_dir / "classifier.pt"),
            labels=LABELS,
        )
        write_json(args.output_dir / "test.json", report)
        print("Test", report["correct"], "of", len(test))
    else:
        if args.output_dir.exists():
            p.error("Use a fresh output directory")
        clips = regions.pose.read_index()
        rows = read_index()
        inputs, text = regions.extract(clips, args.feature_cache, need_text=True)
        train(clips, inputs, text, rows, get_motion(rows, args.feature_cache), args.output_dir)


if __name__ == "__main__":
    main()
