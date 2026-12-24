"""Rank an event window with the selected checkpoint on a CUDA machine."""

import argparse
from pathlib import Path

import cv2
import meva_siglip as action
import meva_siglip_features as features
import numpy as np
import torch


def sample(path, start):
    cap = cv2.VideoCapture(str(path))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not 0 < fps < float("inf"):
            raise ValueError("Cannot open video")
        steps = action.sw.video.STEPS + 54
        frames = {}
        for i in sorted(set(features.TIMES) | set(steps) | set(action.regions.TIMES)):
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, int((start + i / 30) * fps)):
                raise ValueError("Cannot seek video")
            ok, frame = cap.read()
            if not ok:
                raise ValueError("Expected a six-second event window")
            frames[i] = cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA)

        def rgb(offsets):
            return np.stack([frames[i][:, :, ::-1] for i in offsets])

        return (
            rgb(steps),
            rgb(features.TIMES),
            np.stack([frames[i] for i in action.regions.TIMES]),
        )
    finally:
        cap.release()


@torch.inference_mode()
def classify(state, path, start):
    sw = action.sw
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required to encode a new clip")
    video, semantic, classic = sample(path, start)
    encoder, detector = sw.video.networks()
    boxes = sw.video.proposals(detector, video)
    b = torch.from_numpy(boxes)[None]
    if state["selected"] == "fused":
        v = sw.video.embed(
            encoder, [sw.video.crop(video, *candidate) for candidate in boxes]
        )
        regions = action.regions.encode(action.regions.focus.image_encoder(), classic)
        base = state["base"]
        previous = torch.cat(
            [
                sw.blocks(base["video"], b, v[None].float()),
                sw.legacy(base["original"], tuple(t[None] for t in regions)),
            ],
            1,
        )
    del encoder, detector
    net, _ = features.networks()
    x = features.encode(net, features.patches(semantic, boxes[:, :3])).float()[None]
    if state["selected"] == "semantic":
        parts = action.proposals(state["model"], b, x)
        return (parts * state["semantic_weights"][:, None]).sum(1)[0]
    return action.predict(state, b, x, previous)["fused"][0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--start", type=float, default=0.0)
    parser.add_argument(
        "--checkpoint", type=Path, default=action.ROOT / "model" / "classifier.pt"
    )
    args = parser.parse_args()
    if not 0 <= args.start < float("inf"):
        parser.error("Use a finite nonnegative start time")
    state = action.read(args.checkpoint)
    logits = classify(state, args.video, args.start)
    for k in logits.argsort(descending=True):
        print(action.sw.LABELS[k], round(float(logits[k]), 4))
