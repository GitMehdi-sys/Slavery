"""Fit ten action classes on frozen Video Swin features and evaluate by recording."""

import argparse
from pathlib import Path

import meva_regions as old
import meva_swin_features as video
import torch
from media_audit import sha256_file, write_json
from torch.nn import functional as F

ROOT = Path("training/outputs/meva_swin")
LABELS = old.LABELS
INV = torch.tensor(old.INVERSE)
COUNT = len(LABELS)


def targets(rows):
    return torch.tensor([LABELS.index(r["label"]) for r in rows], dtype=torch.long)


def load(cache, mode):
    rows = video.records(mode)
    data = torch.load(cache / (mode + ".pt"), weights_only=True, map_location="cpu")
    keys = [r["range_sha256"] for r in rows]
    if len(set(keys)) != len(rows) or set(data) != set(keys):
        raise ValueError(f"Unexpected {mode} features")
    boxes = torch.zeros(len(rows), video.COUNT, 5)
    views = torch.zeros(len(rows), video.COUNT, 2, 1024)
    actors = torch.zeros(len(rows), 2, 1024)
    for i, key in enumerate(keys):
        b, x = data[key]
        k = len(b)
        if (
            not 1 <= k <= video.COUNT
            or b.shape != (k, 3 if mode == "extra" else 5)
            or x.shape != (k + int(mode == "train"), 2, 1024)
            or not torch.isfinite(x).all()
            or not torch.isfinite(b).all()
            or (b[:, 2] <= 0).any()
        ):
            raise ValueError(f"Invalid features for {key}")
        if mode in ("train", "extra"):
            actors[i] = x[-1]
        if mode != "extra":
            boxes[i, :k] = b
            views[i, :k] = x[:k]
    return rows, boxes, views, actors


def training_match(rows, boxes):
    geometry = video.index("regions")
    if any(r["split"] != "train" for r in rows):
        raise ValueError("Only training may use annotated locations")
    costs = []
    for r, b in zip(rows, boxes, strict=True):
        gt = geometry[r["range_sha256"]]
        people = torch.tensor(
            [video.actor([rect], gt["size"]) for rect in gt["boxes"]]
        ).float()
        dist = torch.cdist(b[:, :2], people[:, :2])
        size = b[:, 2:3].clamp_min(1) / people[:, 2]
        err = dist / torch.maximum(b[:, 2:3], people[:, 2]) + 0.22 * size.log2().abs()
        costs.append(err.amin(1).masked_fill(b[:, 2] == 0, 10))
    return torch.stack(costs)


def vector(x, mean):
    a, b = x.unbind(-2)
    return torch.cat(
        [
            F.normalize(a - mean, dim=-1),
            F.normalize((a + b) / 2 - mean, dim=-1) * 0.65,
            F.normalize(a - b, dim=-1) * 0.8,
        ],
        dim=-1,
    )


def ridge(x, y, reg=1.0):
    # Dual solve for high-dimensional descriptors. Each class receives equal total weight.
    weight = y.bincount(minlength=COUNT).float()
    gram = x @ x.T
    gram.diagonal().add_(reg * weight[y] / weight.mean())
    return x.T @ torch.linalg.solve(gram, F.one_hot(y, COUNT).float())


def fit_local(x, y):
    paired = INV[y] != y
    a = torch.cat([x, x[paired].flip(1)])
    t = torch.cat([y, INV[y[paired]]])
    mean = a.mean((0, 1))
    vec = vector(a, mean)
    # A separate antisymmetric classifier gives a signed score for each inverse pair.
    signed = torch.zeros(1024, COUNT)
    for i, j in enumerate(INV.tolist()):
        if j <= i:
            continue
        use = (y == i) | (y == j)
        d = F.normalize(x[use, 0] - x[use, 1])
        signs = torch.where(y[use] == i, 1.0, -1.0)
        v = d.T @ torch.linalg.solve(d @ d.T + 2 * torch.eye(len(d)), signs)
        signed[:, i] = F.normalize(v, dim=0)
        signed[:, j] = -signed[:, i]
    return {"mean": mean, "head": ridge(vec, t, 1.5), "signed": signed}


def valid(b):
    return b[:, :, 2] > 0


def priors(boxes):
    # Normalize confidence separately for human detections and motion peaks.
    conf, quality = boxes[:, :, 3], boxes[:, :, 4]
    human = conf > 0
    level = torch.zeros_like(quality)
    for mask in [human, ~human]:
        q = quality * mask
        level += q / q.amax(1, keepdim=True).clamp_min(1e-6)
    return (level.clamp_min(0.02).log() + human * 0.6).masked_fill(~valid(boxes), -1e4)


def pooled(b, x):
    w = priors(b).softmax(1)
    return (w[:, :, None, None] * x).sum(1)


def fit_bags(b, x, a, y, cost, extra, ey):
    """Score entire clips while teaching the classifier which region to attend to."""
    best, ix = cost.min(1)
    good = best < 0.8
    samples = torch.cat([a, x[good, ix[good]], extra])
    truth = torch.cat([y, y[good], ey])
    flip = truth != INV[truth]
    samples = torch.cat([samples, samples[flip].flip(1)])
    truth = torch.cat([truth, INV[truth[flip]]])
    mean = samples.mean((0, 1))
    pos = vector(samples, mean)
    regions = vector(x, mean)
    bias = priors(b)
    # Distant regions are weak negatives because multiple actions can co-occur.
    distant = valid(b) & (cost > 1.2)
    weights = torch.zeros(pos.shape[-1], COUNT, requires_grad=True)
    opt = torch.optim.LBFGS([weights], max_iter=32, line_search_fn="strong_wolfe")

    def step():
        opt.zero_grad()
        logits = regions @ weights
        clip = (logits + 0.5 * bias[:, :, None]).logsumexp(1)
        loss = F.cross_entropy(
            clip, y, weight=1 / y.bincount(minlength=COUNT).float().clamp_min(1)
        )
        loss = loss + F.cross_entropy(
            pos @ weights,
            truth,
            weight=1 / truth.bincount(minlength=COUNT).float().clamp_min(1),
        )
        if distant.any():
            loss = loss + 0.18 * logits[distant].square().mean()
        loss = loss + 0.00014 * weights.square().sum()
        loss.backward()
        return loss

    opt.step(step)
    return mean, weights.detach()


def learn(b, x, a, y, cost, extra, ey):
    closest, where = cost.min(1)
    ok = closest < 0.8
    aligned = x[ok, where[ok]]
    actor = fit_local(torch.cat([a, aligned, extra]), torch.cat([y, y[ok], ey]))
    # Learn to suppress unrelated actors. Background samples are distant from all participants.
    pos = torch.cat([aligned, a])
    neg = x[(cost > 1.2) & valid(b)]
    bg = torch.cat([pos, neg]).mean((0, 1))
    u = vector(torch.cat([pos, neg]), bg)
    gt = torch.cat(
        [torch.ones(len(pos)), torch.full((len(neg),), -len(pos) / max(1, len(neg)))]
    )
    wt = u.T @ torch.linalg.solve(u @ u.T + torch.eye(len(u)) * 3, gt)
    return {
        "actor": actor,
        "main": fit_local(torch.cat([a, aligned]), torch.cat([y, y[ok]])),
        "pooled": fit_local(pooled(b, x), y),
        "background": (bg, wt),
        "bags": fit_bags(b, x, a, y, cost, extra, ey),
    }


def scores(head, x):
    return vector(x, head["mean"]) @ head["head"]


def blocks(model, b, x):
    prior = priors(b)
    mu, w = model["background"]
    salience = vector(x, mu) @ w
    local = scores(model["actor"], x)
    main = scores(model["main"], x)
    whole = scores(model["pooled"], pooled(b, x))
    difference = F.normalize(x[:, :, 0] - x[:, :, 1], dim=-1) @ model["actor"]["signed"]
    mask = valid(b).unsqueeze(-1)

    def pool(z, p):
        return (z + p.unsqueeze(-1)).masked_fill(~mask, -1e4).amax(1)

    adjusted = prior * 0.046 + 0.15 * salience
    family = (local + local[:, :, INV]) * 0.5
    attention = ((family + adjusted[:, :, None]) * 14).softmax(1)
    directed = pool(family, adjusted) + (attention * difference).sum(1) * 0.55
    center, weights = model["bags"]
    bag = vector(x, center) @ weights
    outputs = [
        (bag + 0.5 * prior[:, :, None]).logsumexp(1),
        whole,
        pool(main, adjusted),
        pool(local, prior * 0.035),
        pool(local, adjusted),
        directed,
        (local * adjusted.softmax(1)[:, :, None]).sum(1),
    ]
    return old.standard(torch.stack(outputs, 1))


def choose(logits, y):
    # Learn a convex blend from predictions made on unseen training days.
    weights = torch.zeros(logits.shape[1], requires_grad=True)
    opt = torch.optim.LBFGS([weights], max_iter=60, line_search_fn="strong_wolfe")

    def step():
        opt.zero_grad()
        w = weights.softmax(0)
        z = (logits * w[:, None]).sum(1)
        ce = F.cross_entropy(z * 2.1, y, weight=1 / y.bincount().float())
        loss = ce + 0.16 * w.square().sum()
        loss.backward()
        return loss

    opt.step(step)
    return weights.detach().softmax(0)


def cached_regions(rows, cache):
    values = [
        torch.load(
            cache / (r["range_sha256"] + ".pt"), weights_only=True, map_location="cpu"
        )
        for r in rows
    ]
    result = tuple(map(torch.stack, zip(*values, strict=True)))
    old.check_features(result, len(rows))
    return result


def legacy(model, inputs):
    raw, region, motion = old.responses(model, inputs)
    return old.standard(
        old.candidates(
            torch.full((len(old.BLOCKS),), 1 / len(old.BLOCKS)), raw, region, motion
        )[:, 1:]
    )


NAMES = [
    "bags",
    "pooled",
    "main",
    "actor",
    "salience",
    "direction",
    "average",
    "region",
    "flow",
    "combined",
]


def fit(train, aux, cache):
    rows, b, x, a = train
    aux_rows, _, _, extra = aux
    if rows != [r for r in old.pose.read_index() if r["split"] == "train"]:
        raise ValueError("Unexpected training rows")
    y, ey = targets(rows), targets(aux_rows)
    cost = training_match(rows, b)
    full = cached_regions(rows, cache)
    text = torch.load(cache / "phrases.pt", weights_only=True, map_location="cpu").mean(
        1
    )
    gt = old.targets(rows, full[0])
    days = sorted({r["recording"][:10] for r in rows})
    predictions = torch.zeros(len(y), len(NAMES), COUNT)
    diagnostic = torch.zeros(len(y), COUNT)
    for day in [*days, None]:
        use = torch.tensor([r["recording"][:10] != day for r in rows])
        keep = torch.tensor(
            [r["recording"][:10] != day for r in aux_rows], dtype=torch.bool
        )
        model = learn(b[use], x[use], a[use], y[use], cost[use], extra[keep], ey[keep])
        base = old.learn(old.select(full, use), y[use], gt[use], text)
        if day is not None:
            diagnostic[~use] = scores(model["actor"], a[~use])
            z = blocks(model, b[~use], x[~use])
            classic = legacy(base, old.select(full, ~use))
            predictions[~use] = torch.cat([z, classic], 1)
    weights = choose(predictions, y)
    hits = (predictions.argmax(-1) == y[:, None]).sum(0)
    correct = ((predictions * weights[:, None]).sum(1).argmax(1) == y).sum()
    run = {
        "trainer_sha256": sha256_file(Path(__file__)),
        "encoder_sha256": sha256_file(Path(video.__file__)),
        "encoder": "Swin3D_B_Weights.KINETICS400_IMAGENET22K_V1",
        "indices": {
            file.name: sha256_file(file)
            for file in [
                video.ROOT / f"meva_{key}.json"
                for key in (
                    "actions",
                    "extra",
                    "more",
                    "regions",
                    "examples",
                    "motion_examples",
                )
            ]
        },
        "labels": LABELS,
        "training_days": days,
        "training_count": len(y),
        "additional": len(ey),
        "training_match": int((cost.amin(1) < 0.8).sum()),
        "selection_correct": int(correct),
        "annotated_crop_diagnostic": int((diagnostic.argmax(1) == y).sum()),
        "fold_counts": dict(zip(NAMES, hits.tolist(), strict=True)),
        "weights": dict(zip(NAMES, weights.tolist(), strict=True)),
    }
    print(run, flush=True)
    return {
        "video": model,
        "original": base,
        "weights": weights,
        "run": run,
    }, predictions


def predict(state, b, x, regional):
    parts = torch.cat(
        [blocks(state["video"], b, x), legacy(state["original"], regional)], 1
    )
    return (parts * state["weights"][:, None]).sum(1)


def report(state, data, cache):
    rows, b, x, _ = data
    z = predict(state, b, x, cached_regions(rows, cache))
    if not torch.isfinite(z).all():
        raise ValueError("Nonfinite prediction")
    info = old.results(rows, z)
    print(
        "Top-1",
        info["correct"],
        "/",
        len(rows),
        "macro F1",
        round(info["metrics"]["macro_f1"], 4),
    )
    return info


@torch.inference_mode()
def predict_video(state, path, start):
    """Predict a six-second event window, using only pixels at inference."""
    import cv2
    import numpy as np

    if not torch.cuda.is_available():
        raise RuntimeError("Use a CUDA machine for Video Swin inference")
    classic = old.local(path, start)
    camera = cv2.VideoCapture(str(path))
    try:
        fps = camera.get(cv2.CAP_PROP_FPS)
        if not camera.isOpened() or not 0 < fps < float("inf"):
            raise ValueError("Unable to read video")
        frames = []
        for i in video.STEPS + 54:
            if not camera.set(cv2.CAP_PROP_POS_FRAMES, int((start + i / 30) * fps)):
                raise ValueError("Unable to seek to frame")
            ok, image = camera.read()
            if not ok:
                raise ValueError("Incomplete video")
            frames.append(
                cv2.resize(image, (1280, 720), interpolation=cv2.INTER_AREA)[:, :, ::-1]
            )
    finally:
        camera.release()
    frames = np.stack(frames)
    net, det = video.networks()
    b = video.proposals(det, frames)
    x = video.embed(net, [video.crop(frames, *box) for box in b]).float()
    regions = old.encode(old.focus.image_encoder(), classic)
    regional = tuple(t[None] for t in regions)
    return predict(state, torch.from_numpy(b)[None], x[None], regional)[0]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--features", type=Path, default=ROOT)
    p.add_argument(
        "--regions", type=Path, default=Path("training/outputs/region_features")
    )
    p.add_argument("--out", type=Path, required=True)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--evaluate", action="store_true")
    mode.add_argument("--predict", type=Path)
    p.add_argument("--start", type=float, default=0)
    p.add_argument("--main-only", action="store_true")
    args = p.parse_args()
    torch.set_num_threads(1)
    path = args.out / "classifier.pt"
    if not 0 <= args.start < float("inf") or (args.start and not args.predict):
        p.error("Use a finite nonnegative --start with --predict")
    if args.main_only and (args.evaluate or args.predict):
        p.error("--main-only applies to training")
    if args.evaluate or args.predict:
        state = torch.load(path, weights_only=True, map_location="cpu")
        if state["run"]["labels"] != LABELS:
            raise ValueError("Unexpected class order")
        if args.predict:
            logits = predict_video(state, args.predict, args.start)
            for i in logits.argsort(descending=True):
                print(LABELS[i], round(float(logits[i]), 4))
            return
        if any(
            sha256_file(video.ROOT / filename) != digest
            for filename, digest in state["run"]["indices"].items()
        ):
            raise ValueError("Training index changed after fitting")
        test = load(args.features, "test")
        if test[0] != old.pose.test_rows():
            raise ValueError("Unexpected test records")
        result = report(state, test, args.regions)
        result["checkpoint_sha256"] = sha256_file(path)
        result["needed_for_80_percent"] = (4 * len(test[0]) + 4) // 5
        result["initial_correct"] = sum(
            p["predicted"] == p["expected"] for p in result["predictions"][:30]
        )
        result["reserve_correct"] = result["correct"] - result["initial_correct"]
        write_json(args.out / "test.json", result)
        return
    if args.out.exists():
        raise FileExistsError("Choose a fresh output directory")
    train = load(args.features, "train")
    aux = (
        ([], None, None, torch.empty(0, 2, 1024))
        if args.main_only
        else load(args.features, "extra")
    )
    state, folds = fit(train, aux, args.regions)
    args.out.mkdir(parents=True)
    old.pose.base.save_checkpoint(path, state)
    torch.save(folds, args.out / "folds.pt")
    val = report(state, load(args.features, "val"), args.regions)
    write_json(args.out / "validation.json", dict(run=state["run"], **val))


if __name__ == "__main__":
    main()
