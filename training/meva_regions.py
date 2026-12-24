"""Action recognition from multiple moving regions in a six-second clip."""

import argparse
import itertools
import json
import subprocess
from pathlib import Path

import cv2
import meva_focus as focus
import meva_pose as pose
import meva_stream as ms
import numpy as np
import requests
import torch
from media_audit import sha256_file, write_json
from torch.nn import functional as F

TIMES = (9, 24, 39, 54, 66, 78, 90, 102, 114, 126, 141, 156, 171)
COUNT = 6


def decode(row, body):
    select = "+".join(f"eq(n,{row['skip_frames'] + v})" for v in TIMES)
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
        f"select='{select}',scale=1280:720:flags=area",
        "-fps_mode",
        "passthrough",
        "-frames:v",
        str(len(TIMES)),
        "-threads",
        "1",
        "-pix_fmt",
        "bgr24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    out = subprocess.run(cmd, input=ms.unpack_h264(body), stdout=subprocess.PIPE, timeout=60, check=True)
    return np.frombuffer(out.stdout, np.uint8).reshape(len(TIMES), 720, 1280, 3)


def motion_boxes(frames):
    gray = np.stack(
        [
            cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (640, 360), interpolation=cv2.INTER_AREA)
            for f in frames
        ]
    ).astype(np.float32)
    diff = np.abs(np.diff(gray, axis=0))
    change = np.clip((diff - 12) / 40, 0, 1)
    # Prefer motion in the middle of the window. Normalize by the typical motion at each scale.
    activity = change[4:8].mean(0) * 0.7 + change[2:10].mean(0) * 0.3
    broad = change.mean(0)
    proposals = []
    for size in [16, 32, 64, 128]:
        dims = (size, size)
        score = cv2.boxFilter(activity, -1, dims, borderType=cv2.BORDER_CONSTANT)
        avg = cv2.boxFilter(broad, -1, dims, borderType=cv2.BORDER_CONSTANT)
        score = score * (size**0.72) * np.clip((score + 0.02) / (avg + 0.02), 0.5, 1.6)
        peaks = cv2.dilate(score, np.ones((size + 1, size + 1), np.uint8))
        y, x = np.where((peaks == score) & (score > 0.035))
        proposals.extend((score[v, u], int(u), int(v), size) for v, u in zip(y, x))
    boxes = []
    for score, x, y, size in sorted(proposals, reverse=True):
        if any(np.hypot(x - u, y - v) < 0.95 * max(size, s) for u, v, s, _ in boxes):
            continue
        boxes.append((x, y, size, score))
        if len(boxes) == COUNT:
            break
    if not boxes:
        boxes.append((320, 180, 128, 0.0))
    boxes.extend([(*boxes[0][:3], 0.0)] * (COUNT - len(boxes)))
    return np.asarray(boxes, dtype=np.float32)


def regions(frames, boxes):
    crops = []
    for x, y, size, _ in boxes:
        side = int(size * 4.5)
        l = int(np.clip(x * 2 - side // 2, 0, 1280 - side))
        t = int(np.clip(y * 2 - side // 2, 0, 720 - side))
        crops.append(
            np.stack(
                [
                    cv2.resize(f[t : t + side, l : l + side], (160, 160), interpolation=cv2.INTER_LINEAR)
                    for f in frames
                ]
            )
        )
    return np.stack(crops)


@torch.inference_mode()
def appearance(net, crops, boxes, scene):
    # Center frame from each motion peak plus one view of the entire scene.
    keep = max(1, int((boxes[:, 3] > 0).sum()))
    views = [scene] + [
        cv2.resize(im, (224, 224), interpolation=cv2.INTER_CUBIC) for c in crops[:keep] for im in c[[6]]
    ]
    pixels = torch.from_numpy(np.stack(views)[:, :, :, ::-1].copy()).permute(0, 3, 1, 2).float() / 255
    mean = torch.tensor([0.48145466, 0.4578275, 0.40821073]).view(3, 1, 1)
    std = torch.tensor([0.26862954, 0.26130258, 0.27577711]).view(3, 1, 1)
    raw = F.normalize(net.encode_image((pixels - mean) / std))
    embeddings = raw[1:].reshape(keep, 1, 512)
    return raw[0].clone(), torch.cat((embeddings, embeddings[:1].expand(COUNT - keep, -1, -1)))


def movement(crop):
    gray = np.stack(
        [
            cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (64, 64), interpolation=cv2.INTER_AREA)
            for f in crop
        ]
    )
    raw = np.abs(np.diff(gray.astype(np.float32), axis=0))
    delta = np.clip((raw - 10) / 60, 0, 1)
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST)
    flow.setFinestScale(1)
    speeds = np.stack([flow.calc(a, b, None) for a, b in itertools.pairwise(gray)])
    u, v = np.moveaxis(np.clip(speeds / 6, -1, 1), -1, 0)
    cols = np.stack([delta, delta * np.abs(u), delta * v, delta * np.abs(v)], axis=-1)
    density = cols.reshape(12, 4, 16, 4, 16, 4).mean((2, 4))
    grouped = density.reshape(4, 3, 4, 4, 4).mean(1)
    summary = density.mean((1, 2))
    center = density[:, 1:3, 1:3].mean((1, 2))
    # Signed change in motion, including appearance and disappearance.
    signed = np.concatenate([summary, center], 1)
    return np.concatenate([signed.flatten(), grouped.flatten()])


def temporal(crops, boxes):
    keep = max(1, int((boxes[:, 3] > 0).sum()))
    f = torch.from_numpy(np.stack([movement(c) for c in crops[:keep]]))
    return torch.cat([f, f[:1].expand(COUNT - keep, -1)])


TARGETS = Path(__file__).with_suffix(".json")
OUTPUT = Path("training/outputs/meva_regions")
LABELS = sorted(focus.PROMPTS)
INVERSE = [1, 0, 2, 3, 5, 4, 7, 6, 8, 9]


def targets(rows, boxes):
    data = json.loads(TARGETS.read_text())
    if set(data) != {r["range_sha256"] for r in rows} or any(r["split"] != "train" for r in rows):
        raise ValueError("Expected the fixed set of training boxes")
    out = []
    for row, b in zip(rows, boxes, strict=True):
        item = data[row["range_sha256"]]
        gt = torch.tensor(item["boxes"]) * (torch.tensor([640, 360] * 2) / torch.tensor(item["size"] * 2))
        center = (gt[:, :2] + gt[:, 2:]) / 2
        scale = (gt[:, 3] - gt[:, 1]).clamp_min(10)
        # Match the nearest actor or interacting object, accounting for scale.
        distance = torch.cdist(b[:, :2], center) / torch.maximum(scale[None], b[:, 2:3])
        cost = distance + 0.18 * torch.log2(b[:, 2:3] / scale[None]).abs()
        out.append(cost.amin(1).masked_fill(b[:, 3] == 0, 100))
    return torch.stack(out)


def standard(z):
    return (z - z.mean(-1, keepdim=True)) / z.std(-1, keepdim=True).clamp_min(1e-6)


def fit_head(x, y):
    # Use a lightly regularized class-balanced ridge classifier.
    center = x.mean(0)
    z = F.normalize(x - center)
    count = y.bincount(minlength=len(LABELS))
    coef = torch.linalg.solve(z @ z.T + torch.diag(count[y].float() / 10), F.one_hot(y, len(LABELS)).float())
    return center, z.T @ coef


def predict_head(head, x):
    mean, w = head
    return F.normalize(x - mean, dim=-1) @ w


def reverse(x):
    s = x.shape[:-1]
    # Time reversal exchanges motion bins and reverses signed vertical flow.
    a = x[..., :96].reshape(*s, 12, 2, 4).flip(-3)
    b = x[..., 96:].reshape(*s, 4, 16, 4).flip(-3)
    a[..., 2] *= -1
    b[..., 2] *= -1
    return torch.cat([a.flatten(-3), b.flatten(-3)], -1)


def valid(boxes):
    mask = boxes[:, :, 3] > 0
    mask[:, 0] = True
    return mask


def averaging(boxes):
    p = boxes[:, :, 3].sqrt() * valid(boxes)
    p[:, 0] += 0.1
    return F.normalize(p, p=1)


def summary(boxes, flow, x):
    w = averaging(boxes).unsqueeze(-1)
    energy = flow[:, :, :96].reshape(len(x), COUNT, 12, 8)
    level = energy[:, :, :, 0].mean(-1, keepdim=True)
    relative = energy / (level.unsqueeze(-1) + 0.02)
    # Pool clip context separately from the best local region.
    temporal = torch.cat([flow, relative.flatten(2) * 0.08], -1)
    return (x * w).sum(1), torch.cat([(temporal * w).sum(1), temporal[:, 0]], -1)


def learn(inputs, y, cost, text):
    boxes, flow, scene, x = inputs
    avg, motion = summary(boxes, flow, x)
    best, index = cost.min(1)
    good = best < 1
    idx = torch.arange(len(y))[good], index[good]
    yl = y[good]
    # A reversed door opening or carrying motion need not describe the same action.
    inv = torch.tensor(INVERSE)[yl]
    paired = inv != yl
    fx = flow[idx]
    augmented = torch.cat([fx, reverse(fx[paired])])
    # Classify opposite actions from the difference between forward and reversed motion.
    directions = []
    for a, b in enumerate(INVERSE):
        if b <= a:
            continue
        pair = (yl == a) | (yl == b)
        v = F.normalize(fx[pair] - reverse(fx[pair]))
        sign = torch.where(yl[pair] == a, 1.0, -1.0)
        w = v.T @ torch.linalg.solve(v @ v.T + 2 * torch.eye(len(sign)), sign)
        directions.append((a, b, F.normalize(w, dim=0)))
    return {
        "directions": directions,
        "scene": fit_head(scene, y),
        "pooled": fit_head(avg, y),
        "motion": fit_head(motion, y),
        "localized": fit_head(x[idx], yl),
        "flow": fit_head(augmented, torch.cat([yl, inv[paired]])),
        "text": text,
        "ref": x[valid(boxes)].mean(0),
        "scene_ref": scene.mean(0),
        "scenes": scene[good],
        "centers": boxes[idx][:, :2],
        "locations": F.one_hot(yl, len(LABELS)).float(),
    }


def spatial(model, boxes, scene):
    # Match nearby image locations only when the backdrop looks similar.
    a = F.normalize(scene - model["scene_ref"])
    b = F.normalize(model["scenes"] - model["scene_ref"])
    sim = (a @ b.T).clamp(0, 1) ** 4
    center = torch.cdist(boxes[:, :, :2], model["centers"])
    proximity = torch.exp(-center / 50)
    return torch.log1p(5 * ((sim[:, None, :] * proximity) @ model["locations"]))


def pool(z, boxes):
    mask = valid(boxes).unsqueeze(-1)
    penalty = averaging(boxes).clamp_min(0.001).log().unsqueeze(-1)
    return (z + 0.32 * penalty).masked_fill(~mask, -1e4).amax(1)


def direction(flow):
    e = flow[:, :, :96].reshape(len(flow), COUNT, 12, 2, 4).mean(-2)
    d = e[:, :, :, 0]
    before = d[:, :, :5].mean(2)
    after = d[:, :, 7:].mean(2)
    stop = (before - after) / (before + after + 0.025)
    vertical = e[:, :, 3:9, 2].mean(2) / (e[:, :, 3:9, 3].mean(2) + 0.015)
    sitting = vertical + 0.55 * stop
    # Positive vertical flow means downward movement in image coordinates.
    zero = stop * 0
    return torch.stack(
        [stop, -stop, zero, zero, -0.5 * sitting, 0.5 * sitting, sitting, -sitting, zero, zero], -1
    )


BLOCKS = ["scene", "pooled", "motion", "local", "flow", "language", "location", "joint", "directed"]


def responses(model, inputs):
    boxes, flow, scene, x = inputs
    avg, motion = summary(boxes, flow, x)
    whole = [predict_head(model[k], z) for k, z in zip(BLOCKS[:3], [scene, avg, motion], strict=True)]
    loc = standard(predict_head(model["localized"], x))
    act = standard(predict_head(model["flow"], flow))
    phrases = standard((x - model["ref"]) @ model["text"].T)
    where = spatial(model, boxes, scene)
    joint = loc + phrases + act + where
    directed = joint + direction(flow) * 2
    single = [pool(z, boxes) for z in [loc, act, phrases, where, joint, directed]]
    raw = standard(torch.stack(whole + single, 1))
    local = loc + phrases + 0.6 * act + where
    regional = standard(pool(local, boxes))
    # Weight each direction estimate by visual support for either member of its pair.
    prior = direction(flow)
    contrast = F.normalize(flow - reverse(flow), dim=-1)
    penalty = averaging(boxes).clamp_min(0.001).log()
    change = torch.zeros(len(x), len(LABELS), 2)
    for a, b, w in model["directions"]:
        prob = ((local[:, :, a] + local[:, :, b] + penalty) * 0.5).masked_fill(~valid(boxes), -1e5).softmax(1)
        learned = (contrast @ w) * 5
        combined = (prior[:, :, a] * 2 + learned + act[:, :, a] - act[:, :, b]) / 3
        d = (prob[:, :, None] * torch.stack([learned, combined], -1)).sum(1)
        change[:, a, :] = d
        change[:, b, :] = -d
    return raw, regional, change


METHODS = ["blend", "regional", "forward_reverse", "combined_direction"]


def candidates(weights, raw, regional, change):
    base = (weights[:, None] * raw).sum(1)
    mixed = (base + regional) * 0.5
    symmetric = (mixed + mixed[:, INVERSE]) * 0.5
    return torch.stack(
        [base, mixed, symmetric + change[:, :, 0] * 0.7, symmetric + change[:, :, 1] * 0.55], 1
    )


def select(inputs, mask):
    return tuple(x[mask] for x in inputs)


def fit(inputs, y, cost, days, text):
    held = torch.empty(len(y), len(BLOCKS), len(LABELS))
    regional = torch.empty(len(y), len(LABELS))
    change = torch.empty(len(y), len(LABELS), 2)
    for day in sorted(set(days)):
        test = torch.tensor([d == day for d in days])
        model = learn(select(inputs, ~test), y[~test], cost[~test], text)
        held[test], regional[test], change[test] = responses(model, select(inputs, test))
    model = learn(inputs, y, cost, text)
    # Learn nonnegative weights with cross entropy on held-out training days.
    weights = torch.zeros(len(BLOCKS), requires_grad=True)
    opt = torch.optim.LBFGS([weights], max_iter=40, line_search_fn="strong_wolfe")

    def closure():
        opt.zero_grad()
        w = weights.softmax(0)
        logits = (held * w[:, None]).sum(1) * 1.8
        loss = F.cross_entropy(logits, y, weight=1 / y.bincount().float()) + 0.2 * w.square().sum()
        loss.backward()
        return loss

    opt.step(closure)
    model["weights"] = weights.detach().softmax(0)
    # Choose the variant on the four training folds, before validation or test.
    options = candidates(model["weights"], held, regional, change)
    hit = options.argmax(2) == y[:, None]
    balanced = (hit / y.bincount()[y, None]).sum(0) / len(LABELS)
    model["method"] = int(balanced.argmax())
    model["counts"] = hit.sum(0)
    return model, held


def scores(model, inputs):
    return candidates(model["weights"], *responses(model, inputs))[:, model["method"]]


def encode(net, frames):
    boxes = motion_boxes(frames)
    crops = regions(frames, boxes)
    scene = cv2.resize(frames[6], (224, 224), interpolation=cv2.INTER_AREA)
    context, x = appearance(net, crops, boxes, scene)
    return torch.from_numpy(boxes), temporal(crops, boxes), context, x.squeeze(1)


def check_features(inputs, count):
    expected = ((count, COUNT, 4), (count, COUNT, 352), (count, 512), (count, COUNT, 512))
    if len(inputs) != len(expected) or any(
        x.shape != shape or not torch.isfinite(x).all() for x, shape in zip(inputs, expected, strict=True)
    ):
        raise ValueError("Invalid regional features")


def hashes():
    return {p.name: sha256_file(p) for p in (pose.base.INDEX, pose.context.ADDITIONS, pose.MORE, TARGETS)}


def results(rows, logits):
    truth = torch.tensor([LABELS.index(r["label"]) for r in rows])
    pred = logits.argmax(1)
    return {
        "metrics": pose.base.metrics(pred, truth, LABELS),
        "correct": int((pred == truth).sum()),
        "predictions": [
            {
                "recording": r["recording"],
                "first_frame": r["first_frame"],
                "expected": r["label"],
                "predicted": LABELS[k],
            }
            for r, k in zip(rows, pred.tolist(), strict=True)
        ],
    }


def training_run(rows, inputs, phrases, out):
    if rows != pose.read_index():
        raise ValueError("Unexpected training index")
    if out.exists():
        raise FileExistsError("Use a fresh output directory")
    check_features(inputs, len(rows))
    splits, labels = pose.base.split_rows(rows)
    if labels != LABELS or phrases.shape != (len(LABELS), 3, 512) or not torch.isfinite(phrases).all():
        raise ValueError("Expected ten MEVA actions and their text features")
    mask = torch.tensor([r["split"] == "train" for r in rows])
    train = splits["train"]
    days = [r["recording"][:10] for r in train]
    if set(days).intersection(r["recording"][:10] for r in splits["val"]):
        raise ValueError("Training and validation dates overlap")
    y = torch.tensor([labels.index(r["label"]) for r in train])
    data = select(inputs, mask)
    cost = targets(train, data[0])
    model, held = fit(data, y, cost, days, phrases.mean(1))
    metrics = results(splits["val"], scores(model, select(inputs, ~mask)))
    run = {
        "labels": labels,
        "encoder": focus.IMAGE_MODEL,
        "training_count": len(y),
        "training_days": sorted(set(days)),
        "validation_count": len(splits["val"]),
        "indexes": hashes(),
        "trainer_sha256": sha256_file(Path(__file__)),
        "training_matches_first": int((cost[:, 0] < 1).sum()),
        "training_matches_any": int((cost.amin(1) < 1).sum()),
        "weights": dict(zip(BLOCKS, model["weights"].tolist(), strict=True)),
        "training_fold_correct": dict(
            zip(BLOCKS, (held.argmax(2) == y[:, None]).sum(0).tolist(), strict=True)
        ),
        "variant_correct": dict(zip(METHODS, model["counts"].tolist(), strict=True)),
        "method": METHODS[model["method"]],
        "selection_correct": int(model["counts"][model["method"]]),
        "torch": str(torch.__version__),
        "opencv": cv2.__version__,
    }
    out.mkdir(exist_ok=False, parents=True)
    pose.base.save_checkpoint(out / "classifier.pt", {"run": run, "model": model})
    write_json(out / "validation.json", dict(run=run, **metrics))
    print("Training fold counts", run["training_fold_correct"], "blend", run["selection_correct"])
    print("Validation", metrics["correct"], "of", len(splits["val"]))
    return metrics


def checkpoint(out):
    saved = torch.load(out / "classifier.pt", weights_only=True, map_location="cpu")
    run = saved["run"]
    if run["encoder"] != focus.IMAGE_MODEL or run["indexes"] != hashes() or run["labels"] != LABELS:
        raise ValueError("Incompatible model or changed input data")
    return saved["model"]


def evaluate(rows, inputs, out):
    if rows != pose.test_rows():
        raise ValueError("Expected the unchanged test recordings")
    check_features(inputs, len(rows))
    logits = scores(checkpoint(out), inputs)
    report = results(rows, logits)
    required = (len(rows) * 6 + 9) // 10
    report.update(
        labels=LABELS,
        required_correct_60_percent=required,
        target_met=report["correct"] >= required,
        initial=results(rows[:30], logits[:30])["metrics"],
        reserve=results(rows[30:], logits[30:])["metrics"],
        checkpoint_sha256=sha256_file(out / "classifier.pt"),
    )
    write_json(out / "test.json", report)
    print("Test", report["correct"], "of", len(rows), report["metrics"]["correct_by_label"])
    return report


def local(video, start):
    cap = cv2.VideoCapture(str(video))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not 0 < fps < float("inf"):
            raise ValueError("Cannot read video or frame rate")
        frames = []
        for at in TIMES:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, int((start + at / 30) * fps)):
                raise ValueError("Cannot seek video")
            ok, frame = cap.read()
            if not ok:
                raise ValueError("A six-second clip is required")
            frames.append(cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA))
        return np.stack(frames)
    finally:
        cap.release()


def extract(rows, cache=None, *, need_text=False):
    """Resume from derived tensors alone. Never write the decoded video."""
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        meta = cache / "format.json"
        spec = {
            "encoder": focus.IMAGE_MODEL,
            "times": list(TIMES),
            "regions": COUNT,
            "version": 1,
            "opencv": cv2.__version__,
            "torch": str(torch.__version__),
        }
        if meta.exists():
            if json.loads(meta.read_text()) != spec:
                raise ValueError("Incompatible regional feature cache")
        elif any(cache.iterdir()):
            raise ValueError("Choose an empty cache directory")
        else:
            write_json(meta, spec)
    net = None
    encoded = []
    with requests.Session() as session:
        for i, r in enumerate(rows, 1):
            path = cache / (r["range_sha256"] + ".pt") if cache else None
            if path and path.exists():
                data = torch.load(path, map_location="cpu", weights_only=True)
            else:
                if net is None:
                    net = focus.image_encoder()
                data = encode(net, decode(r, ms.fetch_range(r, session)))
                if path:
                    pose.base.save_checkpoint(path, tuple(z.detach().clone() for z in data))
            check_features(tuple(z[None] for z in data), 1)
            encoded.append(data)
            print("Ready", i, "of", len(rows), flush=True)
    phrases = None
    if need_text:
        path = cache / "phrases.pt" if cache else None
        if path and path.exists():
            phrases = torch.load(path, map_location="cpu", weights_only=True)
        else:
            phrases = focus.text_features(net if net is not None else focus.image_encoder(), LABELS)
            if path:
                pose.base.save_checkpoint(path, phrases)
    return tuple(map(torch.stack, zip(*encoded, strict=True))), phrases


def main():
    p = argparse.ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--evaluate", action="store_true")
    action.add_argument("--example", type=int)
    action.add_argument("--predict", type=Path)
    p.add_argument("--output-dir", type=Path, default=OUTPUT)
    p.add_argument("--feature-cache", type=Path, help="Optional local directory for derived features only")
    p.add_argument("--start", type=float, default=0.0)
    args = p.parse_args()
    if not 0 <= args.start < float("inf") or (args.start and not args.predict):
        p.error("Use --start with --predict and a finite nonnegative offset")
    cv2.setNumThreads(1)
    out = args.output_dir
    if args.predict or args.example is not None:
        model = checkpoint(out)
        if args.predict:
            frames = local(args.predict, args.start)
        else:
            val = [r for r in pose.read_index() if r["split"] == "val"]
            if not 0 <= args.example < len(val):
                p.error("Invalid example")
            r = val[args.example]
            frames = decode(r, ms.fetch_range(r))
        inputs = tuple(z[None] for z in encode(focus.image_encoder(), frames))
        pred = scores(model, inputs)[0]
        print(
            json.dumps({LABELS[i]: pred[i].item() for i in pred.argsort(descending=True).tolist()}, indent=2)
        )
        return
    if args.evaluate:
        checkpoint(out)
        rows = pose.test_rows()
    else:
        if out.exists():
            p.error("Use a fresh output directory")
        rows = pose.read_index()
    inputs, phrases = extract(rows, args.feature_cache, need_text=not args.evaluate)
    if args.evaluate:
        evaluate(rows, inputs, out)
    else:
        training_run(rows, inputs, phrases, out)


if __name__ == "__main__":
    main()
