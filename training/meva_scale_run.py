"""Run the public-data experiment in a fresh, CUDA-enabled workspace."""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import meva_ranges as mr
import torch
from meva_scale_eval import eval_cache
from meva_scale_extract import DEST, resolve, train_cache
from meva_scale_fit import evaluate, train
from torchvision.models.video import swin3d_t
from ultralytics import YOLO


def checked_yolo(name, digest):
    from ultralytics.utils.downloads import attempt_download_asset

    path = Path(attempt_download_asset(name))
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected detector weights for {name}")
    return YOLO(str(path))


def detectors():
    baseline = checked_yolo(
        "yolo11n.pt", "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1"
    )
    improved = checked_yolo(
        "yolo11s.pt", "85a76fe86dd8afe384648546b56a7a78580c7cb7b404fc595f97969322d502d5"
    )
    return improved, baseline


def validation(net, detector, baseline, rows):
    eval_cache(net, detector, baseline, rows, "val")
    selected = train(net)
    print("Selected", selected, flush=True)
    evaluate(net, "val")


def compare(net, detector, baseline, rows):
    if not (DEST / "selection.json").is_file():
        raise FileNotFoundError("Freeze a model before evaluating")
    for name, part in [
        ("test", rows),
        ("comparison", json.loads(Path("comparison.json").read_text())),
    ]:
        eval_cache(net, detector, baseline, part, name)
        evaluate(net, name)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evaluate", action="store_true")
    args = p.parse_args()
    if not torch.cuda.is_available():
        raise RuntimeError("Requires a CUDA GPU with H.264 hardware decoding")
    net = swin3d_t(weights="DEFAULT", progress=False).eval().cuda()
    detector, baseline = detectors()
    sets = json.loads(Path("public.json").read_text())
    if any("label" in row for row in sets["test"]):
        raise ValueError("Test labels must stay off the training host")
    tags = {r["recording"] for group in sets.values() for r in group}
    with ThreadPoolExecutor(6) as pool:
        jobs = {tag: pool.submit(mr.retry, mr.index, tag) for tag in sorted(tags)}
        indexed = resolve(sets, jobs)
    if any(len(indexed[k]) != len(sets[k]) for k in sets):
        raise ValueError("Incomplete index")
    if args.evaluate:
        compare(net, detector, baseline, indexed["test"])
    else:
        done = train_cache(net, indexed["train"])
        if len(done) != len(sets["train"]):
            raise RuntimeError("Retry missing video ranges before fitting")
        validation(net, detector, baseline, indexed["val"])


if __name__ == "__main__":
    main()
