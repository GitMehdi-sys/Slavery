"""Separate action family recognition from inverse-pair direction using training folds."""

import meva_siglip as m
import torch
from media_audit import write_json

GROUPS = ((0, 1), (2,), (3,), (4, 5), (6, 7), (8,), (9,))
OUT = m.ROOT / "pairs"


def grouped(z):
    return torch.stack([z[..., list(group)].mean(-1) for group in GROUPS], -1)


def design(z):
    return torch.stack(
        [z[..., a] - z[..., b] for a, b in [g for g in GROUPS if len(g) == 2]], -1
    )


def fit(z, y):
    columns = torch.tensor(
        [next(i for i, g in enumerate(GROUPS) if k in g) for k in range(10)]
    )
    group = columns[y]
    raw = grouped(z)
    mu = raw.mean(0)
    std = raw.std(0).clamp_min(0.3)
    norm = (raw - mu) / std
    features = torch.cat([raw, norm], 1)
    weights = m.sw.choose(features, group)
    change = design(z)
    coefs = []
    for j, (a, b) in enumerate(g for g in GROUPS if len(g) == 2):
        keep = (y == a) | (y == b)
        x = change[keep, :, j]
        target = torch.where(y[keep] == a, 1.0, -1.0)
        # Ridge regularization shrinks the direction signal when evidence is weak.
        coef = torch.linalg.solve(
            x.T @ x + torch.eye(x.shape[1]) * len(x) * 0.25, x.T @ target
        )
        coefs.append(coef)
    return {
        "columns": columns,
        "mu": mu,
        "std": std,
        "weights": weights,
        "coefs": torch.stack(coefs, 1),
    }


def predict(model, z):
    raw = grouped(z)
    norm = (raw - model["mu"]) / model["std"]
    family = (torch.cat([raw, norm], 1) * model["weights"][:, None]).sum(1)
    delta = (design(z) * model["coefs"]).sum(1)
    full = family[:, model["columns"]].clone()
    for j, (a, b) in enumerate(g for g in GROUPS if len(g) == 2):
        full[:, a] += delta[:, j] * 0.6
        full[:, b] -= delta[:, j] * 0.6
    return full


def run():
    torch.set_num_threads(1)
    base = m.read(m.ROOT / "model" / "classifier.pt")
    z = m.read(m.ROOT / "model" / "folds.pt")
    rows = m.sw.video.records("train")
    y = m.sw.targets(rows)
    held = torch.empty(len(rows), 10)
    for day in base["report"]["days"]:
        use = torch.tensor([r["recording"][:10] != day for r in rows])
        held[~use] = predict(fit(z[use], y[use]), z[~use])
    model = fit(z, y)
    val, b, x, _ = m.data("val")
    _, _, v, _ = m.sw.load(m.sw.ROOT, "val")
    f = torch.cat(
        [m.proposals(base["model"], b, x), m.video_blocks(val, b, v, base["base"])], 1
    )
    result = m.regions.results(val, predict(model, f))
    hit = int((held.argmax(1) == y).sum())
    print("Training-fold selection", hit, "validation", result["correct"])
    OUT.mkdir(exist_ok=False, parents=True)
    torch.save(model, OUT / "head.pt")
    write_json(OUT / "validation.json", {"fold_correct": hit, **result})


if __name__ == "__main__":
    run()
