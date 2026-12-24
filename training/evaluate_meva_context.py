"""Compare three frozen action classifiers on disjoint recordings, one clip per recording."""

import argparse
import json
from pathlib import Path

import cv2
import meva_actions as baseline
import meva_context as context
import meva_focus as focus
import meva_fusion as fusion
import meva_stream
import requests
import torch
from media_audit import sha256_file, write_json

TEST = Path(__file__).with_name("meva_test.json")
RESERVE = Path(__file__).with_name("meva_reserve.json")


def read_test():
    balanced = json.loads(TEST.read_text())
    reserve = json.loads(RESERVE.read_text())
    rows = balanced + reserve
    original = context.read_index()
    forbidden = {r["recording"] for r in original}
    train_days = {r["recording"][:10] for r in original if r["split"] == "train"}
    labels = sorted(focus.PROMPTS)
    if any(
        r["split"] != "test" or r["recording"][:10] in train_days or r["label"] not in labels for r in rows
    ):
        raise ValueError("Invalid test split")
    if len(balanced) != 30 or not all(sum(r["label"] == label for r in balanced) == 3 for label in labels):
        raise ValueError("Expected three clips per action on the initial test")
    if len(reserve) != 39 or len({r["recording"] for r in rows} - forbidden) != len(rows):
        raise ValueError("Missing or repeated test recording")
    if len({r["range_sha256"] for r in original + rows}) != len(original) + len(rows):
        raise ValueError("Duplicate content")
    return rows


def compare(paths, rows, full, video, flow, images):
    if rows != read_test():
        raise ValueError("Expected the fixed test indexes")
    a, b, c = [torch.load(p / "classifier.pt", map_location="cpu", weights_only=True) for p in paths]
    labels = a["run"]["labels"]
    for state in (a, b, c):
        run = state["run"]
        if run["labels"] != labels or run["manifest_sha256"] != sha256_file(baseline.INDEX):
            raise ValueError("Incompatible training runs")
    if any(state["run"]["extra_sha256"] != sha256_file(context.ADDITIONS) for state in [b, c]):
        raise ValueError("Training index changed")
    actual = torch.tensor([labels.index(r["label"]) for r in rows])
    predictions = {
        "baseline": baseline.scores(a["head"], full).argmax(1),
        "context": context.rank(b["model"], flow, images).argmax(1),
        "fusion": fusion.scores(c["model"], video, flow, images).argmax(1),
    }
    report = {
        "labels": labels,
        "test_sha256": sha256_file(TEST),
        "reserve_sha256": sha256_file(RESERVE),
        "classifiers": [sha256_file(p / "classifier.pt") for p in paths],
        "predictions": [
            {
                "recording": r["recording"],
                "expected": r["label"],
                "split": "initial" if i < 30 else "reserve",
                **{k: labels[v[i].item()] for k, v in predictions.items()},
            }
            for i, r in enumerate(rows)
        ],
    }
    for name, ix in [("initial", slice(0, 30)), ("reserve", slice(30, None)), ("combined", slice(None))]:
        report[name] = {}
        for key, pred in predictions.items():
            metrics = baseline.metrics(pred[ix], actual[ix], labels)
            report[name][key] = metrics
            print(
                name,
                key,
                sum(metrics["correct_by_label"].values()),
                len(actual[ix]),
                metrics["accuracy"],
                metrics["macro_f1"],
            )
    write_json(paths[-1] / "test.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fusion", type=Path, default=fusion.OUTPUT)
    parser.add_argument("--context", type=Path, default=context.OUTPUT)
    parser.add_argument("--baseline", type=Path, default=baseline.OUTPUT)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    rows = read_test()
    video_net = baseline.backbone()
    image_net = focus.image_encoder()
    feats = []
    with requests.Session() as session:
        for i, r in enumerate(rows, 1):
            body = meva_stream.fetch_range(r, session)
            window = meva_stream.decode_frames(r, body, baseline.NUM_FRAMES, baseline.FRAME_SIZE)
            full = video_net(baseline.normalize_clip(window, False)[None])[0]
            rgb = focus.prepare(meva_stream.decode_frames(r, body, 24, 448))
            feats.append((full, *fusion.encode(rgb, video_net, image_net)))
            print(f"Evaluated {i}/{len(rows)}", flush=True)
    compare((args.baseline, args.context, args.fusion), rows, *map(torch.stack, zip(*feats, strict=True)))
