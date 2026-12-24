"""Ten-action classifier using whole-scene objects and short pose tracks."""

import argparse
import itertools
import json
import subprocess
from pathlib import Path

import cv2
import meva_actions as base
import meva_context as context
import meva_focus as focus
import meva_stream as ms
import numpy as np
import requests
import torch
from media_audit import sha256_file, write_json
from torch.nn import functional as F

WEIGHTS = Path.home() / ".cache/torch/hub/checkpoints/yolo11n-pose.pt"
POSE_SHA256 = "869e83fcdffdc7371fa4e34cd8e51c838cc729571d1635e5141e3075e9319dc0"
OBJECTS = Path(__file__).resolve().parents[1] / "src/models/yolo11n.pt"
OUTPUT = Path("training/outputs/meva_pose")
TIMES = (15, 38, 57, 73, 85, 95, 107, 123, 142, 165)


def frames(row, body):
    start = row["skip_frames"]
    selected = "+".join(f"eq(n,{start + v})" for v in TIMES)
    filters = f"select='{selected}',scale=640:360:flags=area"
    res = subprocess.run(
        [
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
            filters,
            "-fps_mode",
            "passthrough",
            "-frames:v",
            "10",
            "-threads",
            "1",
            "-pix_fmt",
            "bgr24",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        input=ms.unpack_h264(body),
        stdout=subprocess.PIPE,
        timeout=60,
        check=True,
    )
    return np.frombuffer(res.stdout, np.uint8).reshape(10, 360, 640, 3).copy()


def infer(pose, objects, frames):
    people = []
    for res in pose.predict(
        list(frames), verbose=False, device="cpu", conf=0.12, imgsz=640, rect=True, max_det=25
    ):
        people.append(
            np.concatenate(
                [res.boxes.data.numpy(), res.keypoints.data.numpy().reshape(len(res.boxes), 51)], 1
            )
        )
    scene = [
        r.boxes.data.numpy()
        for r in objects.predict(
            list(frames[[1, 5, 8]]), verbose=False, device="cpu", conf=0.12, imgsz=640, rect=True, max_det=60
        )
    ]
    return people, scene


def locate(frames):
    gray = np.array([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames], dtype=np.float32)
    delta = np.abs(np.diff(gray, axis=0))
    # Suppress weak motion from compression, foliage and camera shake.
    strength = np.maximum(delta - 12, 0).clip(0, 75)
    motion = (
        (strength * np.array([0.25, 0.6, 1, 1.5, 2, 1.5, 1, 0.6, 0.25])[:, None, None])
        .sum(0)
        .astype(np.float32)
    )
    energy = cv2.boxFilter(motion, -1, (30, 42), borderType=cv2.BORDER_CONSTANT)
    regions = []
    for _ in range(4):
        y, x = np.unravel_index(np.argmax(energy), energy.shape)
        if energy[y, x] <= 0:
            x, y = 320, 180
        left, top = np.clip([int(x) - 48, int(y) - 48], 0, [544, 264])
        regions.append((left, top))
        energy[max(y - 58, 0) : y + 59, max(x - 58, 0) : x + 59] = 0
    return regions


def zoom(net, frames):
    regions = locate(frames)
    batch = []
    for frame in frames[[0, 2, 4, 5, 7, 9]]:
        crops = [
            cv2.resize(frame[y : y + 96, x : x + 96], (240, 240), interpolation=cv2.INTER_CUBIC)
            for x, y in regions
        ]
        canvas = np.full((512, 512, 3), 114, np.uint8)
        for i, crop in enumerate(crops):
            left, top = (i % 2) * 256 + 8, (i // 2) * 256 + 8
            canvas[top : top + 240, left : left + 240] = crop
        batch.append(canvas)
    result = []
    for res in net.predict(batch, verbose=False, device="cpu", conf=0.12, imgsz=512, rect=True, max_det=30):
        people = np.concatenate(
            [res.boxes.data.numpy(), res.keypoints.data.numpy().reshape(len(res.boxes), 51)], 1
        )
        keep = []
        for p in people:
            col = int((p[0] + p[2]) // 512)
            row = int((p[1] + p[3]) // 512)
            x, y = regions[row * 2 + col]
            xy = np.array([256 * col + 8, 256 * row + 8])
            box = p[:4].reshape(2, 2)
            if (box[0] < xy - 3).any() or (box[1] > xy + 243).any():
                continue
            box[:] = (box - xy) / 2.5 + [x, y]
            pts = p[6:].reshape(-1, 3)[:, :2]
            pts[:] = (pts - xy) / 2.5 + [x, y]
            keep.append(p)
        result.append(np.array(keep, dtype=np.float32).reshape(-1, 57))
    return result


def use_zoom(people):
    return sum(bool(len(group)) for group in people) < 7


def center(box):
    return (box[:2] + box[2:4]) / 2


def height(box):
    return max(8.0, box[3] - box[1])


def tracks(people):
    """Greedy short-term association by position and size within one clip."""
    result = []
    for i, boxes in enumerate(people):
        proposals = []
        for j, track in enumerate(result):
            last = max(track)
            if i - last > 3:
                continue
            prev = track[last]
            for k, box in enumerate(boxes):
                dist = np.linalg.norm(center(prev) - center(box)) / max(height(prev), height(box))
                cost = dist + 0.45 * abs(np.log(height(prev) / height(box)))
                if cost < 0.95 + 0.25 * (i - last):
                    proposals.append((cost, j, k))
        matched = set()
        for _, j, k in sorted(proposals):
            if k not in matched and i not in result[j]:
                matched.add(k)
                result[j][i] = boxes[k]
        result.extend({i: box} for k, box in enumerate(boxes) if k not in matched)
    return result


def activity(track, gray):
    energy = 0.0
    for i, b in track.items():
        x, y, u, v = np.maximum(b[:4], 0).astype(int)
        patch = gray[:, y:v, x:u]
        if not patch.size:
            continue
        movement = np.abs(patch[min(9, i + 1)] - patch[max(0, i - 1)]).mean()
        energy += (0.2 + b[4]) * (1 + min(40, movement)) ** 0.5 * (1 if 2 <= i <= 7 else 0.5)
    return energy


def combine(people, extra):
    groups = list(people)
    if extra is not None:
        for i, boxes in zip([0, 2, 4, 5, 7, 9], extra, strict=True):
            active = list(groups[i])
            for box in boxes:
                if all(
                    np.linalg.norm(center(box) - center(b)) > 0.25 * max(height(box), height(b))
                    for b in active
                ):
                    active.append(box)
            groups[i] = np.array(active).reshape(-1, 57)
    return groups


def select_track(frames, groups):
    gray = np.array([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames], dtype=np.float32)
    return max(tracks(groups), key=lambda t: activity(t, gray), default={})


def views(frames, track):
    if track:
        centers = np.stack([center(b) for b in track.values()])
        x, y = centers.mean(0)
        side = np.clip(
            max(1.75 * np.median([height(b) for b in track.values()]), np.ptp(centers, 0).max() + 45), 60, 360
        )
    else:
        left, top = locate(frames)[0]
        x, y, side = left + 48, top + 48, 128
    left, top = np.clip([int(x - side / 2), int(y - side / 2)], 0, [640 - int(side), 360 - int(side)])
    region = frames[:, top : top + int(side), left : left + int(side)]
    return [region[i] for i in (1, 5, 8)] + [frames[5]]


@torch.inference_mode()
def visual(net, frames, groups):
    patches = views(frames, select_track(frames, groups))
    pixels = np.stack([cv2.resize(p, (224, 224), interpolation=cv2.INTER_CUBIC)[:, :, ::-1] for p in patches])
    x = torch.from_numpy(pixels).permute(0, 3, 1, 2).float() / 255
    mean = torch.tensor([0.48145466, 0.4578275, 0.40821073]).view(3, 1, 1)
    std = torch.tensor([0.26862954, 0.26130258, 0.27577711]).view(3, 1, 1)
    return F.normalize(net.encode_image((x - mean) / std))


def pose_shape(p):
    k = p[6:].reshape(17, 3)
    # COCO joint order. Measure positions relative to person height.
    scale = height(p)
    head = k[0, :2]
    neck = k[[5, 6], :2].mean(0)
    hip = k[[11, 12], :2].mean(0)
    knee = k[[13, 14], :2].mean(0)
    wrists = k[[9, 10], :2]
    ears = k[[3, 4], :2]
    distance = np.linalg.norm(wrists - ears, axis=1) / scale
    visible = np.minimum(k[[9, 10], 2], k[[3, 4], 2])
    torso = (hip - neck) / scale
    thighs = (knee - hip) / scale
    relative = (wrists - neck) / scale
    return np.array(
        [
            (p[2] - p[0]) / scale,
            (head[1] - p[1]) / scale,
            abs(torso[0]),
            torso[1],
            abs(thighs[0]),
            thighs[1],
            min(np.linalg.norm(wrists - head, axis=1)) / scale,
            max(visible * np.exp(-7 * distance)),
            min(relative[:, 1]),
            max(relative[:, 1]),
            np.linalg.norm(wrists[0] - wrists[1]) / scale,
            min(abs(relative[:, 0])),
            max(abs(relative[:, 0])),
            k[9:11, 2].mean(),
            k[13:, 2].mean(),
        ],
        np.float32,
    )


def transitions(track):
    key = sorted(track)
    shapes = np.stack([pose_shape(track[i]) for i in key])
    boxes = np.stack([track[i][:4] for i in key])
    h = np.maximum(8, boxes[:, 3] - boxes[:, 1])
    span = max(np.median(h), 8)
    n = 2 if len(key) >= 5 else 1
    start, end = boxes[:n].mean(0), boxes[-n:].mean(0)
    delta = (end - start) / span
    dh = delta[3] - delta[1]
    dx = abs(delta[0] + delta[2]) / 2
    index = np.argmin(np.abs(np.array(key) - 4.5))
    dip = ((h[:n].mean() + h[-n:].mean()) / 2 - h[index]) / span
    change = shapes[-n:].mean(0) - shapes[:n].mean(0)
    movement = np.array(
        [
            dx,
            dh,
            delta[1],
            delta[3],
            dip,
            abs(dh),
            key[0] / 9,
            key[-1] / 9,
            len(key) / 10,
            np.log1p(span),
            np.ptp(h) / span,
        ]
    )
    return np.concatenate(
        [movement, shapes.mean(0), shapes[index], change, shapes.max(0) - shapes.min(0)]
    ).clip(-6, 6)


def geometry(frames, groups, objects):
    # Use the same six time points whether or not a zoom pass was needed.
    visible = [groups[i] for i in (0, 2, 4, 5, 7, 9)]
    counts = np.log1p([len(g) for g in visible])
    gray = np.array([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames], np.float32)
    activity_map = np.maximum(np.abs(np.diff(gray, axis=0)) - 14, 0)
    movement = activity_map.mean((1, 2))
    scene = []
    for boxes in objects:
        classes = boxes[:, 5]
        scene.append(
            [
                np.log1p(np.isin(classes, ids).sum())
                for ids in [(0,), (2, 5, 7), (24, 26, 28), (56, 57, 60), (67,), (32,)]
            ]
        )
    scene = np.asarray(scene)
    activity_car = []
    for boxes, energy in zip(objects, np.array_split(activity_map, 3), strict=True):
        mask = np.zeros(gray.shape[1:], bool)
        for p in boxes[np.isin(boxes[:, 5], [2, 5, 7])]:
            x, y, u, v = p[:4].astype(int)
            pad = max(3, (u - x) // 5)
            mask[max(0, y - pad) : v + pad, max(0, x - pad) : u + pad] = True
        activity_car.append(energy[:, mask].sum() / (energy.sum() + 1))
    summary = np.r_[
        scene.mean(0),
        scene[-1] - scene[0],
        counts,
        counts[-2:].mean() - counts[:2].mean(),
        activity_car,
        np.log1p(movement),
        np.log((movement[-3:].mean() + 0.01) / (movement[:3].mean() + 0.01)),
    ]
    candidates = sorted(tracks(groups), key=lambda t: activity(t, gray), reverse=True)
    if candidates:
        motions = np.stack([transitions(t) for t in candidates[:5]])
    else:
        motions = np.zeros((1, 71))
    # Retain strong posture changes even in multi-person scenes.
    stable = [t for t in candidates if len(t) >= 4 and min(t) <= 3 and max(t) >= 6]
    signed = np.array([transitions(t)[1] for t in stable[:6]] or [0.0])
    details = np.r_[
        motions[0],
        motions.mean(0),
        motions[:, :11].min(0),
        motions[:, :11].max(0),
        signed.min(),
        signed.max(),
        len(stable),
    ]
    return torch.tensor(np.r_[summary, details], dtype=torch.float32)


def encode(frames, pose, detector, net):
    people, objects = infer(pose, detector, frames)
    groups = combine(people, zoom(pose, frames) if use_zoom(people) else None)
    return geometry(frames, groups, objects), visual(net, frames, groups)


MORE = Path(__file__).with_name("meva_more.json")
BLOCKS = ("scene", "posture", "transitions", "appearance", "change", "semantics", "motion_prior")


def read_index():
    rows = context.read_index()
    more = ms.read_index(MORE)
    known = {row["recording"] for row in rows}
    training_days = {r["recording"][:10] for r in rows if r["split"] == "train"}
    if any(r["split"] != "train" or r["recording"][:10] not in training_days for r in more):
        raise ValueError("Additions must use training days only")
    if len({r["recording"] for r in more} - known) != len(more):
        raise ValueError("Duplicate recording in additions")
    base.split_rows(rows + more)
    return rows + more


def blocks(d, x):
    # The first 32 columns summarize objects and motion in the scene.
    # Track summaries follow, with signed posture changes at the end.
    transition = d[:, [18, 19, 20, 21, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 42, 196, 197, 198]]
    return [
        d[:, :32],
        d[:, 32:],
        transition,
        torch.cat((x[:, :3].mean(1), 0.6 * x[:, 3]), 1),
        torch.cat((x[:, 2] - x[:, 0], x[:, 1] - 0.5 * (x[:, 2] + x[:, 0])), 1),
    ]


def motion_prior(d, labels):
    # Weak cues for opposite directions. A person vanishing near a car can
    # suggest entry. Movement of the same track relative to its feet helps
    # discriminate sitting from standing.
    car = d[:, 19:22].mean(1).clamp(0, 1)
    arrival = torch.tanh(d[:, 18] * 2 + d[:, 31] * 0.6)
    rise = (d[:, 33] + d[:, 196] + d[:, 197]).clamp(-0.6, 0.6)
    values = {
        "enter_vehicle": car * (1 - arrival),
        "exit_vehicle": car * (1 + arrival),
        "sit_down": (-rise).clamp_min(0),
        "stand_up": rise.clamp_min(0),
    }
    return torch.stack([values.get(label, torch.zeros_like(car)) for label in labels], 1)


def standardize(scores):
    return F.normalize(scores - scores.mean(1, keepdim=True), dim=1)


def learn(d, x, y, labels, phrases):
    heads = []
    for i, z in enumerate(blocks(d, x)):
        scale = z.std(0).clamp_min(0.01) if i < 3 else torch.ones(z.shape[1])
        mean = z.mean(0)
        a = ((z - mean) / scale).clamp(-4, 4)
        head = focus.ridge(a, y, len(labels))
        heads.append((mean, scale, head))
    return {"heads": heads, "reference": x.mean(0), "phrases": phrases, "labels": labels}


def responses(model, d, x):
    scores = []
    for z, (mean, scale, head) in zip(blocks(d, x), model["heads"], strict=True):
        a = ((z - mean) / scale).clamp(-4, 4)
        scores.append(standardize(F.normalize(a - head["center"]) @ head["weight"]))
    relative = x - model["reference"]
    similarities = torch.einsum("bpd,cpd->bc", relative[:, :3], model["phrases"])
    similarities += torch.einsum("bd,cd->bc", relative[:, 3], model["phrases"][:, 1])
    scores.append(standardize(similarities))
    scores.append(standardize(motion_prior(d, model["labels"])))
    return torch.stack(scores, 1)


def fit(d, x, y, days, labels, phrases):
    if len(set(days)) < 2:
        raise ValueError("Cross-validation requires distinct training days")
    held = torch.empty(len(y), len(BLOCKS), len(labels))
    for day in sorted(set(days)):
        fold = torch.tensor([key == day for key in days])
        sub = learn(d[~fold], x[~fold], y[~fold], labels, phrases)
        held[fold] = responses(sub, d[fold], x[fold])
    # Choose a simple global blend by balanced accuracy on held-out training days.
    grid = (
        torch.tensor(
            [w for w in itertools.product(range(5), repeat=len(BLOCKS)) if sum(w) == 4], dtype=torch.float32
        )
        / 4
    )
    predictions = torch.einsum("nm,bmc->nbc", grid, held)
    hit = predictions.argmax(2) == y
    balanced = (hit / y.bincount()[y]).sum(1) / len(labels)
    # Average near-tied candidates within one percentage point to stabilize
    # selection when some classes have only a handful of examples.
    weights = grid[balanced >= balanced.max() - 0.01].mean(0)
    model = learn(d, x, y, labels, phrases)
    model["weights"] = weights
    blended = (weights[:, None] * held).sum(1)
    model["selection_accuracy"] = float((blended.argmax(1) == y).float().mean())
    return model


def scores(model, d, x):
    return (model["weights"][:, None] * responses(model, d, x)).sum(1)


def training_run(rows, d, x, text, out):
    if rows != read_index():
        raise ValueError("Unexpected clip order")
    splits, labels = base.split_rows(rows)
    if labels != sorted(focus.PROMPTS):
        raise ValueError("Expected all ten MEVA actions")
    check_features(d, x, len(rows))
    if text.shape != (len(labels), 3, 512) or not torch.isfinite(text).all():
        raise ValueError("Invalid text features")
    mask = torch.tensor([r["split"] == "train" for r in rows])
    days = [r["recording"][:10] for r in splits["train"]]
    if set(days).intersection(r["recording"][:10] for r in splits["val"]):
        raise ValueError("Recording day overlap")
    y = torch.tensor([labels.index(r["label"]) for r in rows])
    model = fit(d[mask], x[mask], y[mask], days, labels, text)
    pred = scores(model, d[~mask], x[~mask]).argmax(1)
    metrics = base.metrics(pred, y[~mask], labels)
    run = {
        "labels": labels,
        "training_count": len(days),
        "validation_count": len(splits["val"]),
        "training_days": sorted(set(days)),
        "selection_accuracy": model["selection_accuracy"],
        "training_per_class": dict(zip(labels, y[mask].bincount().tolist(), strict=True)),
        "weights": dict(zip(BLOCKS, model["weights"].tolist(), strict=True)),
        "trainer_sha256": sha256_file(Path(__file__)),
        "indexes": {p.name: sha256_file(p) for p in (base.INDEX, context.ADDITIONS, MORE)},
        "pose_sha256": POSE_SHA256,
        "objects_sha256": sha256_file(OBJECTS),
        "encoder": focus.IMAGE_MODEL,
        "torch": str(torch.__version__),
    }
    out.mkdir(exist_ok=False, parents=True)
    base.save_checkpoint(out / "classifier.pt", {"model": model, "run": run})
    write_json(
        out / "validation.json",
        {
            "run": run,
            "validation": metrics,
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
    print("Validation", metrics["accuracy"], "weights", run["weights"])
    return metrics


def check_features(d, x, count):
    if d.shape != (count, 199) or x.shape != (count, 4, 512):
        raise ValueError("Incorrect feature shapes")
    if not torch.isfinite(d).all() or not torch.isfinite(x).all():
        raise ValueError("Non-finite features")


def test_rows():
    import evaluate_meva_context as evaluation

    test = evaluation.read_test()
    rows = read_index()
    if {r["recording"] for r in rows}.intersection(r["recording"] for r in test):
        raise ValueError("Test recording in training or validation")
    if len({r["range_sha256"] for r in rows + test}) != len(rows) + len(test):
        raise ValueError("Duplicated content")
    return test


def checkpoint(out):
    state = torch.load(out / "classifier.pt", weights_only=True, map_location="cpu")
    run = state["run"]
    if (
        run["encoder"] != focus.IMAGE_MODEL
        or run["objects_sha256"] != sha256_file(OBJECTS)
        or run["pose_sha256"] != POSE_SHA256
    ):
        raise ValueError("Encoder mismatch")
    if any(run["indexes"][p.name] != sha256_file(p) for p in (base.INDEX, context.ADDITIONS, MORE)):
        raise ValueError("Clip index changed")
    return state


def evaluate(rows, d, x, out):
    if rows != test_rows():
        raise ValueError("Expected original test recordings")
    check_features(d, x, len(rows))
    state = checkpoint(out)
    labels = state["run"]["labels"]
    pred = scores(state["model"], d, x).argmax(1)
    y = torch.tensor([labels.index(r["label"]) for r in rows])
    report = {
        "labels": labels,
        "checkpoint_sha256": sha256_file(out / "classifier.pt"),
        "predictions": [
            {"recording": r["recording"], "expected": r["label"], "predicted": labels[k]}
            for r, k in zip(rows, pred.tolist(), strict=True)
        ],
    }
    for key, s in [("initial", slice(30)), ("reserve", slice(30, None)), ("combined", slice(None))]:
        report[key] = base.metrics(pred[s], y[s], labels)
        print(key, report[key]["accuracy"], report[key]["macro_f1"])
    report["required_correct_90_percent"] = (9 * len(rows) + 9) // 10
    report["correct"] = int((pred == y).sum())
    report["target_met"] = report["correct"] >= report["required_correct_90_percent"]
    write_json(out / "test.json", report)
    return report


def encoders():
    from ultralytics import YOLO

    if not WEIGHTS.exists():
        url = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n-pose.pt"
        with requests.get(url, timeout=(15, 60)) as response:
            response.raise_for_status()
            import hashlib

            if hashlib.sha256(response.content).hexdigest() != POSE_SHA256:
                raise ValueError("Unexpected pose weights")
            WEIGHTS.parent.mkdir(exist_ok=True, parents=True)
            with WEIGHTS.open("xb") as f:
                f.write(response.content)
    if sha256_file(WEIGHTS) != POSE_SHA256:
        raise ValueError("Pose weight checksum mismatch")
    return YOLO(str(WEIGHTS)), YOLO(str(OBJECTS)), focus.image_encoder()


def local(video, start):
    cap = cv2.VideoCapture(str(video))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not 0 < fps < float("inf"):
            raise ValueError("Video could not be opened or has no usable frame rate")
        out = []
        for frame in TIMES:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, int((start + frame / 30) * fps)):
                raise ValueError("Could not seek video")
            ok, image = cap.read()
            if not ok:
                raise ValueError("Video must contain the requested six-second window")
            out.append(cv2.resize(image, (640, 360), interpolation=cv2.INTER_AREA))
        return np.stack(out)
    finally:
        cap.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--predict", type=Path)
    source.add_argument("--example", type=int)
    source.add_argument("--evaluate", action="store_true")
    parser.add_argument("--start", type=float, default=0.0)
    args = parser.parse_args()
    if not 0 <= args.start < float("inf") or (args.start and not args.predict):
        parser.error("Use --start with --predict and a finite nonnegative offset")
    cv2.setNumThreads(1)
    rows = read_index()
    splits, labels = base.split_rows(rows)
    if args.example is not None or args.predict:
        saved = checkpoint(args.output_dir)
        info = {"experimental": True}
        if args.predict:
            clip = local(args.predict, args.start)
        else:
            if not 0 <= args.example < len(splits["val"]):
                parser.error("Invalid validation example")
            row = splits["val"][args.example]
            clip = frames(row, ms.fetch_range(row))
            info.update(expected=row["label"], recording=row["recording"])
        d, x = encode(clip, *encoders())
        values = scores(saved["model"], d[None], x[None])[0]
        info["scores"] = {labels[i]: values[i].item() for i in values.argsort(descending=True).tolist()}
        print(json.dumps(info, indent=2))
        return
    if args.evaluate:
        checkpoint(args.output_dir)
        rows = test_rows()
    elif args.output_dir.exists():
        parser.error("Choose a fresh directory to preserve the saved run")
    nets = encoders()
    feats = []
    with requests.Session() as session:
        for i, row in enumerate(rows, 1):
            clip = frames(row, ms.fetch_range(row, session))
            feats.append(encode(clip, *nets))
            print("Encoded", i, "of", len(rows), flush=True)
    d, x = map(torch.stack, zip(*feats, strict=True))
    if args.evaluate:
        evaluate(rows, d, x, args.output_dir)
    else:
        training_run(rows, d, x, focus.text_features(nets[-1], labels), args.output_dir)


if __name__ == "__main__":
    main()
