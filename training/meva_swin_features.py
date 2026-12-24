"""Stream public MEVA ranges into a frozen Video Swin encoder. No video files."""

import json
import subprocess
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import meva_stream as ms
import numpy as np
import torch
from torchvision.models.detection import fasterrcnn_resnet50_fpn_v2
from torchvision.models.video import Swin3D_B_Weights, swin3d_b

ROOT = Path(__file__).parent if "__file__" in globals() else Path.cwd()
STEPS = np.rint(np.linspace(0, 72, 16)).astype(int)
COUNT = 10


def index(name):
    return json.loads((ROOT / f"meva_{name}.json").read_text())


def records(mode):
    data = index("actions") + index("extra") + index("more")
    train = [r for r in data if r["split"] == "train"]
    if mode == "extra":
        aux = index("examples")
        samples = [dict(aux[s["id"]], **s) for s in index("motion_examples")]
        if not {s["recording"] for s in samples} <= {s["recording"] for s in train}:
            raise ValueError("Extra example outside training recordings")
        return samples
    if mode == "test":
        data = index("test") + index("reserve")
    rows = [r for r in data if r["split"] == mode]
    if mode != "train" and {r["recording"][:10] for r in rows} & {
        r["recording"][:10] for r in train
    }:
        raise ValueError("Overlapping dates")
    return rows


def decode(row, extra):
    body = ms.fetch_range(row)
    steps = STEPS if extra else STEPS + 54
    select = "+".join(f"eq(n,{row['skip_frames'] + v})" for v in steps)
    cmd = [
        "ffmpeg",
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
        "-vsync",
        "0",
        "-frames:v",
        "16",
        "-threads",
        "1",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    raw = subprocess.run(
        cmd, input=ms.unpack_h264(body), stdout=subprocess.PIPE, timeout=90, check=True
    ).stdout
    return np.frombuffer(raw, np.uint8).reshape(16, 720, 1280, 3)


def actor(boxes, size):
    # Prefer the tallest participant in the training annotations.
    l, t, r, b = max(boxes, key=lambda box: box[3] - box[1])
    w, h = size
    return ((l + r) * 640 / w, (t + b) * 360 / h, np.clip((b - t) * 720 / h, 36, 450))


def crop(frames, x, y, height, *unused):
    side = int(np.clip(1.65 * height, 64, 720))
    left = int(np.clip(x - side // 2, 0, 1280 - side))
    top = int(np.clip(y - side // 2, 0, 720 - side))
    return np.stack(
        [
            cv2.resize(f[top : top + side, left : left + side], (224, 224))
            for f in frames
        ]
    )


@torch.inference_mode()
def proposals(det, frames):
    # No annotation or recording metadata enters this function.
    tensor = (
        torch.from_numpy(frames[[4, 8, 12]]).cuda().permute(0, 3, 1, 2).float() / 255
    )
    preds = det(list(tensor))
    gray = np.stack(
        [cv2.resize(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), (640, 360)) for f in frames]
    ).astype(np.float32)
    energy = np.clip((np.abs(np.diff(gray, axis=0)) - 8) / 50, 0, 1)
    activity = 0.55 * energy[5:10].mean(0) + 0.45 * energy.mean(0)
    people, motion = [], []
    for i in (1, 0, 2):
        p = preds[i]
        ids = p["labels"] == 1
        for (l, t, r, b), conf in zip(
            p["boxes"][ids].tolist(), p["scores"][ids].tolist()
        ):
            if b - t < 24 or conf < 0.42:
                continue
            h = min(b - t, 450)
            e = activity[
                int(t / 2) : int(b / 2) + 1, int(l / 2) : int(r / 2) + 1
            ].mean()
            merit = (0.04 + e) * conf * h**0.35 * (1 if i == 1 else 0.72)
            people.append((merit, (l + r) / 2, (t + b) / 2, h, conf))
    for s in (18, 36, 72, 144):
        v = cv2.boxFilter(activity, -1, (s, s)) * s**0.62
        yy, xx = np.where(
            (v == cv2.dilate(v, np.ones((s + 1, s + 1), np.uint8))) & (v > 0.04)
        )
        motion.extend((v[y, x], 2 * x, 2 * y, 2.45 * s, 0.0) for y, x in zip(yy, xx))
    out = []
    for group, limit in ((people, 6), (motion, COUNT), (people, COUNT)):
        for quality, x, y, h, conf in sorted(group, reverse=True):
            if len(out) >= limit:
                break
            if any(
                np.hypot(x - u, y - v) < 0.55 * max(h, z) and 0.44 < h / z < 2.3
                for u, v, z, *_ in out
            ):
                continue
            out.append((x, y, h, conf, quality))
    return np.array(out or [(640, 360, 380, 0, 0)], dtype=np.float32)


@torch.inference_mode()
def embed(net, views):
    x = torch.from_numpy(np.stack(views)).cuda().permute(0, 4, 1, 2, 3).float() / 255
    x = (
        x - x.new_tensor([0.485, 0.456, 0.406])[None, :, None, None, None]
    ) / x.new_tensor([0.229, 0.224, 0.225])[None, :, None, None, None]
    with torch.autocast("cuda", dtype=torch.float16):
        f = torch.cat([net(z) for z in torch.cat([x, x.flip(2)]).split(10)]).float()
    if not torch.isfinite(f).all():
        raise ValueError("Non-finite embedding")
    return torch.stack(f.chunk(2), dim=1).cpu().half()


def extract(mode, net, det, dest):
    dest = Path(dest)
    dest.mkdir(exist_ok=True, parents=True)
    rows = records(mode)
    locs = index("regions") if mode == "train" else {}
    todo = [r for r in rows if not (dest / (r["range_sha256"] + ".pt")).exists()]
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=3) as pool:
        it = iter(todo)
        queue = deque()
        for _ in range(min(5, len(todo))):
            queue.append(pool.submit(decode, next(it), mode == "extra"))
        for i, row in enumerate(todo, 1):
            frames = queue.popleft().result()
            if new := next(it, None):
                queue.append(pool.submit(decode, new, mode == "extra"))
            key = row["range_sha256"]
            if mode == "extra":
                boxes = np.array([actor([row["actor"]], row["size"])], dtype=np.float32)
            else:
                boxes = proposals(det, frames)
            views = [crop(frames, *box) for box in boxes]
            if mode == "train":
                gt = locs[key]
                views.append(crop(frames, *actor(gt["boxes"], gt["size"])))
            feats = embed(net, views)
            torch.save((torch.from_numpy(boxes), feats), dest / (key + ".pt"))
            if i <= 3 or i % 20 == 0 or i == len(todo):
                print(
                    mode,
                    i,
                    len(todo),
                    "elapsed",
                    round(time.monotonic() - start, 1),
                    flush=True,
                )
    data = {
        r["range_sha256"]: torch.load(
            dest / (r["range_sha256"] + ".pt"), weights_only=True
        )
        for r in rows
    }
    torch.save(data, dest / (mode + ".pt"))


def networks():
    net = swin3d_b(weights=Swin3D_B_Weights.KINETICS400_IMAGENET22K_V1, progress=False)
    net.head = torch.nn.Identity()
    det = fasterrcnn_resnet50_fpn_v2(
        weights="DEFAULT", progress=False, box_score_thresh=0.2
    )
    return net.eval().cuda(), det.eval().cuda()


if __name__ == "__main__":
    import sys

    cv2.setNumThreads(1)
    encoder, detector = networks()
    for split in sys.argv[1:]:
        extract(split, encoder, detector, "swin_features")
