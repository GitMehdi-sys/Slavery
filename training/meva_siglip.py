"""Fit a seven-frame action classifier with recording-day cross-validation."""

import argparse
import json
from pathlib import Path

import meva_regions as regions
import meva_swin as sw
import torch
from media_audit import sha256_file, write_json
from torch.nn import functional as F

ROOT = Path("training/outputs/meva_siglip")
PREVIOUS = sw.ROOT / "main"
REGIONS = sw.ROOT.parent / "region_features"
NAMES = ["overview", "people", "actor", "directed", "language", "joint", "motion"]
INV = sw.INV


def read(p):
    return torch.load(p, weights_only=True, map_location="cpu")


def data(split):
    rows, b, _, _ = sw.load(sw.ROOT, split)
    all_x = {}
    for j in range(0, len(rows), 50):
        part = read(ROOT / f"{split}{j}.pt")
        if set(part) != {r["range_sha256"] for r in rows[j : j + 50]}:
            raise ValueError("Unexpected semantic features")
        all_x.update(part)
    x = torch.zeros(len(rows), 10, 7, 1024)
    a = torch.zeros(len(rows), 7, 1024)
    for i, row in enumerate(rows):
        v = all_x[row["range_sha256"]].float()
        n = int(sw.valid(b[i : i + 1]).sum())
        if (
            v.shape != (n + int(split == "train"), 7, 1024)
            or not torch.isfinite(v).all()
            or (v.norm(dim=-1) - 1).abs().max() > 0.005
        ):
            raise ValueError("Invalid number or contents of proposal features")
        x[i, :n] = v[:n]
        if split == "train":
            a[i] = v[n]
    return rows, b, x, a


def describe(x, mean):
    # The two time scales separate short hand movement from entering a car or sitting.
    center = x[..., 2:5, :].mean(-2)
    sides = (x[..., 0, :] + x[..., -1, :]) * 0.5
    before = x[..., :2, :].mean(-2)
    after = x[..., -2:, :].mean(-2)
    return torch.cat(
        [
            F.normalize(center - mean, dim=-1),
            F.normalize(x.mean(-2) - mean, dim=-1) * 0.75,
            F.normalize(center - sides, dim=-1) * 0.68,
            F.normalize(after - before, dim=-1) * 0.85,
            F.normalize(x[..., 4, :] - x[..., 2, :], dim=-1) * 0.45,
        ],
        -1,
    )


def head(x, y):
    flip = INV[y] != y
    augmented = torch.cat([x, x[flip].flip(1)])
    labels = torch.cat([y, INV[y[flip]]])
    mu = augmented.mean((0, 1))
    return mu, sw.ridge(describe(augmented, mu), labels, 2.0)


def score(model, x):
    mu, w = model
    return describe(x, mu) @ w


def descriptor(b, x, people=False):
    conf = sw.priors(b)
    if people:
        conf = conf + 1.7 * (b[:, :, 3] > 0)
    return (x * conf.softmax(1)[:, :, None, None]).sum(1)


def learn(b, x, a, y, cost, text):
    match, index = cost.min(1)
    good = match < 0.8
    aligned = x[good, index[good]]
    local = head(torch.cat([a, aligned]), torch.cat([y, y[good]]))
    negative = x[sw.valid(b) & (cost > 1.2)]
    pos = torch.cat([a, aligned])
    samples = torch.cat([pos, negative])
    mu = samples.mean((0, 1))
    z = describe(samples, mu)
    classes = torch.cat(
        [
            torch.ones(len(pos)),
            torch.full((len(negative),), -len(pos) / max(len(negative), 1)),
        ]
    )
    bg = z.T @ torch.linalg.solve(z @ z.T + torch.eye(len(z)) * 4, classes)
    return {
        "overview": head(descriptor(b, x), y),
        "people": head(descriptor(b, x, True), y),
        "local": local,
        "text": text,
        "mu": mu,
        "bg": bg,
    }


def proposals(model, b, x):
    prior = sw.priors(b)
    relevance = describe(x, model["mu"]) @ model["bg"]
    penalty = (prior * 0.045 + relevance * 0.14)[:, :, None]
    logits = score(model["local"], x)
    backward = score(model["local"], x.flip(2))
    # Reversing time only maps the three well-defined inverse pairs.
    paired = INV != torch.arange(len(INV))
    symmetric = torch.where(paired, 0.5 * (logits + backward[:, :, INV]), logits)
    phase = torch.stack(
        [x[:, :, :2].mean(2), x[:, :, 2:5].mean(2), x[:, :, -2:].mean(2)], 2
    )
    semantic = torch.einsum("bnpc,kpc->bnk", phase - model["mu"], model["text"]) / 3
    language = regions.standard(semantic)
    context = regions.standard(symmetric)
    focus = symmetric + penalty
    objects = context + 0.72 * language + penalty * 7
    movement = F.cosine_similarity(x[:, :, 0], x[:, :, 6], dim=-1)
    change = (1 - movement).clamp_min(0).sqrt()
    return regions.standard(
        torch.stack(
            [
                score(model["overview"], descriptor(b, x)),
                score(model["people"], descriptor(b, x, True)),
                (logits + penalty).amax(1),
                focus.amax(1),
                (language + penalty * 9).amax(1),
                objects.amax(1),
                (focus + 0.18 * change[:, :, None]).amax(1),
            ],
            1,
        )
    )


def video_blocks(rows, b, x, base):
    cached = sw.cached_regions(rows, REGIONS)
    return torch.cat(
        [sw.blocks(base["video"], b, x), sw.legacy(base["original"], cached)], 1
    )


def fit(train):
    rows, b, x, a = train
    if rows != [r for r in regions.pose.read_index() if r["split"] == "train"]:
        raise ValueError("Training data mismatch")
    cost = sw.training_match(rows, b)
    y = sw.targets(rows)
    text = read(ROOT / "captions.pt").float()
    oof = torch.empty(len(rows), len(NAMES), 10)
    oracle = torch.empty(len(rows), 10)
    detector = torch.empty_like(oracle)
    days = sorted({r["recording"][:10] for r in rows})
    for day in [*days, None]:
        u = torch.tensor([r["recording"][:10] != day for r in rows])
        model = learn(b[u], x[u], a[u], y[u], cost[u], text)
        if day is not None:
            oof[~u] = proposals(model, b[~u], x[~u])
            oracle[~u] = score(model["local"], a[~u])
            detector[~u] = score(model["local"], x[~u, 0])
    base = read(PREVIOUS / "classifier.pt")
    if base["run"]["training_days"] != days or base["run"]["labels"] != sw.LABELS:
        raise ValueError("Unexpected base classifier")
    base_oof = read(PREVIOUS / "folds.pt")
    all_parts = torch.cat([oof, base_oof], 1)
    weights = sw.choose(all_parts, y)
    semantic_weights = sw.choose(oof, y)
    hits = (all_parts.argmax(-1) == y[:, None]).sum(0)
    report = {
        "days": days,
        "count": len(rows),
        "labels": sw.LABELS,
        "components": dict(
            zip(NAMES + ["swin_" + k for k in sw.NAMES], hits.tolist(), strict=True)
        ),
        "given_actor": int((oracle.argmax(1) == y).sum()),
        "automatic_first": int((detector.argmax(1) == y).sum()),
        "automatic_all": int((oof[:, 2].argmax(1) == y).sum()),
        "fused": int(((all_parts * weights[:, None]).sum(1).argmax(1) == y).sum()),
        "semantic": int(
            ((oof * semantic_weights[:, None]).sum(1).argmax(1) == y).sum()
        ),
        "base_sha256": sha256_file(PREVIOUS / "classifier.pt"),
        "trainer_sha256": sha256_file(Path(__file__)),
    }
    print(report, flush=True)
    return {
        "model": model,
        "base": base,
        "weights": weights,
        "semantic_weights": semantic_weights,
        "report": report,
    }, all_parts


def predict(state, b, x, other):
    z = proposals(state["model"], b, x)
    only = (z * state["semantic_weights"][:, None]).sum(1)
    combined = (torch.cat([z, other], 1) * state["weights"][:, None]).sum(1)
    return {"semantic": only, "fused": combined}


def assess(state, split):
    rows, b, x, _ = data(split)
    refs, boxes, views, _ = sw.load(sw.ROOT, split)
    if rows != refs or not torch.equal(b, boxes):
        raise ValueError("Different video or proposal ordering")
    if split == "test" and rows != regions.pose.test_rows():
        raise ValueError("Changed comparison")
    outputs = predict(state, b, x, video_blocks(rows, boxes, views, state["base"]))
    if any(not torch.isfinite(z).all() for z in outputs.values()):
        raise ValueError("Invalid logits")
    if split == "test":
        name = state["selected"]
        return regions.results(rows, outputs[name])
    return {key: regions.results(rows, z) for key, z in outputs.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evaluate", action="store_true")
    p.add_argument("--out", type=Path, default=ROOT / "model")
    args = p.parse_args()
    torch.set_num_threads(1)
    out = args.out
    path = out / "classifier.pt"
    if args.evaluate:
        if (
            sha256_file(path)
            != json.loads((out / "validation.json").read_text())["checkpoint_sha256"]
        ):
            raise ValueError("Changed classifier")
        state = read(path)
        result = assess(state, "test")
        result["checkpoint_sha256"] = sha256_file(path)
        result["selected"] = state["selected"]
        write_json(out / "test.json", result)
        print(result["correct"], "of 69", result["metrics"])
        return
    if out.exists():
        raise FileExistsError("Use a fresh output directory")
    state, parts = fit(data("train"))
    val = assess(state, "val")
    selected = max(val, key=lambda k: (val[k]["correct"], state["report"][k]))
    state["selected"] = selected
    out.mkdir(parents=True)
    torch.save(state, path)
    torch.save(parts, out / "folds.pt")
    write_json(
        out / "validation.json",
        {
            "selected": selected,
            "run": state["report"],
            "variants": val,
            "checkpoint_sha256": sha256_file(path),
        },
    )
    print("Validation", {k: v["correct"] for k, v in val.items()}, "Selected", selected)


if __name__ == "__main__":
    main()
