"""Rank a 1.9-second event from an indexed MEVA range or a local video file."""

import argparse
import json
from pathlib import Path

import torch
from meva_ranges import OFFSETS
from meva_scale_eval import automatic
from meva_scale_extract import decode, get
from meva_scale_fit import LABELS, METHODS, infer, restore


@torch.inference_mode()
def predict(base, detector, path, frames):
    model, info = restore(base, path)
    track_data, _ = automatic(base, detector, frames)
    raw = infer(model, [track_data], next(base.parameters()).device)
    scores = raw[0, METHODS.index(info["method"])]
    return {LABELS[i]: float(scores[i]) for i in scores.argsort(descending=True)}


def local(path, center):
    import cv2

    video = cv2.VideoCapture(str(path))
    try:
        fps = video.get(cv2.CAP_PROP_FPS)
        if not video.isOpened() or not 0 < fps < float("inf"):
            raise ValueError("Invalid video or frame rate")
        frames = []
        for offset in OFFSETS:
            target = center + offset / 30
            if target < 0 or not video.set(
                cv2.CAP_PROP_POS_FRAMES, round(target * fps)
            ):
                raise ValueError("Cannot seek to requested event")
            ok, bgr = video.read()
            if not ok:
                raise ValueError("Incomplete video at requested event")
            frames.append(torch.from_numpy(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))
        return torch.stack(frames).cuda()
    finally:
        video.release()


def main():
    from meva_scale_run import detectors
    from torchvision.models.video import swin3d_t

    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--video", type=Path)
    source.add_argument("--example", type=int)
    p.add_argument("--center", type=float, default=3.0)
    p.add_argument(
        "--checkpoint",
        type=Path,
        default=Path(__file__).parent / "outputs/meva_scale/tuned.pt",
    )
    args = p.parse_args()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required for raw-video inference")
    if args.video:
        frames = local(args.video, args.center)
    else:
        rows = json.loads(Path(__file__).with_name("meva_scale.json").read_text())
        examples = [r for r in rows if r["split"] == "val"]
        if not 0 <= args.example < len(examples):
            p.error("Choose a valid zero-based validation index")
        row, raw = get(examples[args.example])
        frames = decode(row, raw)
    base = swin3d_t(weights="DEFAULT", progress=False).cuda().eval()
    detector, _ = detectors()
    print(json.dumps(predict(base, detector, args.checkpoint, frames), indent=2))


if __name__ == "__main__":
    main()
