"""Fine-tune both final Video Swin blocks using training tracks and validation only."""

import copy
import hashlib
import json
import math
import time
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F

DEST = Path("scale")
LABELS = [
    "enter_vehicle",
    "exit_vehicle",
    "heavy_carry",
    "open_facility_door",
    "pick_up_object",
    "set_down_object",
    "sit_down",
    "stand_up",
    "talk_on_phone",
    "text_on_phone",
]
CONFUSIONS = ((0, 1, 2), (4, 5), (6, 7), (8, 9))
METHODS = ("strongest", "weighted", "context")


class TemporalHead(nn.Module):
    def __init__(self, base):
        super().__init__()
        self.stage = copy.deepcopy(base.features[-1]).requires_grad_(True)
        self.norm = copy.deepcopy(base.norm).requires_grad_(True)
        self.readout = nn.Sequential(
            nn.LayerNorm(768 * 3), nn.Dropout(0.35), nn.Linear(768 * 3, len(LABELS))
        )

    def forward(self, x):
        x = self.norm(self.stage(x)).mean((2, 3))
        desc = torch.cat(
            [
                x.mean(1),
                x[:, -1] - x[:, 0],
                x[:, 1:3].mean(1) - 0.5 * (x[:, 0] + x[:, -1]),
            ],
            1,
        )
        return self.readout(desc)


def focused_loss(logits, y, weight):
    # The grouped terms penalize confusing opposite actions within a family.
    loss = F.cross_entropy(logits, y, weight=weight, label_smoothing=0.04)
    pair_loss = logits.new_zeros(())
    for group in CONFUSIONS:
        group_ids = torch.tensor(group, device=y.device)
        match = y[:, None] == group_ids[None, :]
        extra = F.cross_entropy(
            logits[:, group_ids], match.long().argmax(1), reduction="none"
        )
        pair_loss = pair_loss + (extra * match.any(1)).mean()
    return loss + 0.4 * pair_loss


def clip_logits(scores, prior, objects):
    # Vehicle, bag, seat and phone evidence is a bounded bonus, never a hard filter.
    bias = torch.maximum(prior, prior.new_tensor(0.025)).log()[:, None]
    bonus = objects[:, [0, 0, 1, 0, 1, 1, 2, 2, 3, 3]].clone()
    bonus[:, 3] = 0
    joint = scores + bias * 0.85
    return torch.stack(
        [scores.amax(0), joint.logsumexp(0), (joint + bonus * 0.85).logsumexp(0)]
    )


@torch.no_grad()
def infer(model, entries, device):
    model.eval()
    n = [len(x["x"]) for x in entries]
    x = torch.cat([d["x"] for d in entries])
    with torch.autocast("cuda", dtype=torch.float16, enabled=device.type == "cuda"):
        pred = torch.cat(
            [
                model(z.to(device, dtype=torch.float32)).float().cpu()
                for z in x.split(48)
            ]
        )
    if not torch.isfinite(pred).all():
        raise FloatingPointError("Invalid evaluation scores")
    return torch.stack(
        [
            clip_logits(z, d["prior"], d["objects"])
            for z, d in zip(pred.split(n), entries, strict=True)
        ]
    )


def train(base, epochs=12, seed=183):
    torch.manual_seed(seed)
    device = next(base.parameters()).device
    parts = [
        torch.load(f, map_location="cpu", weights_only=True)
        for f in sorted(DEST.glob("batch*.pt"), key=lambda p: int(p.stem[5:]))
    ]
    rows = [r for part in parts for r in part["rows"]]
    val = torch.load(DEST / "val.pt", map_location="cpu", weights_only=True)
    if (
        len(val) != 40
        or any(r["recording"][8:10] not in ("05", "07", "09", "11", "12") for r in rows)
        or any(d["recording"][8:10] != "13" for d in val)
    ):
        raise ValueError("Unexpected training or validation partition")
    if len({(r["recording"], r["event"]) for r in rows}) != len(rows):
        raise ValueError("Repeated training event")
    x = torch.cat([part["x"] for part in parts]).to(device)
    y = torch.tensor([LABELS.index(r["label"]) for r in rows], device=device)
    truth = torch.tensor([LABELS.index(d["label"]) for d in val])
    if len(x) != len(rows) or not torch.isfinite(x).all():
        raise ValueError("Unexpected descriptors")
    del parts
    model = TemporalHead(base).to(device)
    ref = model.stage[0].attn.qkv.weight.detach().clone()
    opt = torch.optim.AdamW(
        [
            {"params": model.stage.parameters(), "lr": 5e-5},
            {"params": model.norm.parameters(), "lr": 1e-4},
            {"params": model.readout.parameters(), "lr": 6e-4},
        ],
        weight_decay=0.04,
    )
    steps = math.ceil(len(x) / 48)
    lr = torch.optim.lr_scheduler.OneCycleLR(
        opt, [5e-5, 1e-4, 6e-4], epochs=epochs, steps_per_epoch=steps, pct_start=0.15
    )
    weight = (len(rows) / 10 / y.bincount().float()).sqrt()
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda", init_scale=512)
    best = None
    history = []
    start = time.monotonic()
    for epoch in range(epochs):
        model.train()
        running = torch.zeros((), device=device)
        for ids in torch.randperm(len(x), device=device).split(48):
            opt.zero_grad(set_to_none=True)
            with torch.autocast(
                "cuda", dtype=torch.float16, enabled=device.type == "cuda"
            ):
                inputs = x[ids].float()
                logits = model(F.dropout(inputs, p=0.08, training=True))
                loss = focused_loss(logits.float(), y[ids], weight)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(opt)
            scaler.update()
            lr.step()
            running += loss.detach() * len(ids)
        z = infer(model, val, device)
        hits = (z.argmax(2) == truth[:, None]).sum(0)
        ce = [float(F.cross_entropy(col, truth)) for col in z.unbind(1)]
        change = float((model.stage[0].attn.qkv.weight.detach() - ref).norm())
        item = {
            "epoch": epoch + 1,
            "loss": float(running / len(x)),
            "correct": hits.tolist(),
            "cross_entropy": ce,
            "attention_weight_change": change,
        }
        history.append(item)
        print(item, round(time.monotonic() - start, 1), flush=True)
        for j, method in enumerate(METHODS):
            rank = (int(hits[j]), -ce[j])
            if best is None or rank > best:
                best = rank
                info = {
                    "seed": seed,
                    "epoch": epoch + 1,
                    "validation_correct": rank[0],
                    "validation_count": len(val),
                    "method": method,
                    "count": len(rows),
                    "labels": LABELS,
                    "attention_weight_change": change,
                    "backbone": "Swin3D_T_Weights.KINETICS400_V1",
                    "training_counts": y.bincount().tolist(),
                }
                weights = {k: v.detach().cpu() for k, v in model.state_dict().items()}
                torch.save({"state": weights, "info": info}, DEST / "tuned.pt")
                selected = info
        (DEST / "epochs.json").write_text(json.dumps(history, indent=2))
    if selected["attention_weight_change"] <= 0:
        raise RuntimeError("Transformer attention weights did not update")
    digest = hashlib.sha256((DEST / "tuned.pt").read_bytes()).hexdigest()
    (DEST / "selection.json").write_text(
        json.dumps(dict(selected, sha256=digest), indent=2)
    )
    return selected


def restore(base, path):
    saved = torch.load(path, map_location="cpu", weights_only=True)
    model = TemporalHead(base)
    model.load_state_dict(saved["state"])
    return model.to(next(base.parameters()).device).eval(), saved["info"]


def evaluate(base, split):
    # Only predictions are generated on the GPU. Test labels stay off the training host.
    checkpoint = DEST / "tuned.pt"
    manifest = json.loads((DEST / "selection.json").read_text())
    if hashlib.sha256(checkpoint.read_bytes()).hexdigest() != manifest["sha256"]:
        raise ValueError("Checkpoint changed after validation")
    model, info = restore(base, checkpoint)
    rows = torch.load(DEST / f"{split}.pt", map_location="cpu", weights_only=True)
    device = next(model.parameters()).device
    logits = infer(model, rows, device)[:, METHODS.index(info["method"])]
    results = [
        {
            "source": r["source"],
            "predicted": LABELS[int(z.argmax())],
            "scores": z.tolist(),
        }
        for r, z in zip(rows, logits, strict=True)
    ]
    if all("diagnostic" in r for r in rows):
        supplied = [
            {"x": r["diagnostic"], "prior": torch.ones(1), "objects": torch.zeros(1, 4)}
            for r in rows
        ]
        diagnostic = infer(model, supplied, device)[:, 0]
        for r, z in zip(results, diagnostic, strict=True):
            r["given_actor"] = LABELS[int(z.argmax())]
    (DEST / f"{split}_predictions.json").write_text(json.dumps(results))
    print("Predictions", split, len(results), flush=True)
