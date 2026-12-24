"""Extract proposal descriptors, keeping downloaded frames in memory."""

import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import meva_stream as ms
import numpy as np
import torch

MODEL = "google/siglip2-large-patch16-256"
REV = "787800c8990e6f058423089178e718139608408c"
TIMES = (24, 54, 76, 90, 104, 126, 156)


def patches(frames, boxes):
    out = []
    for x, y, h in boxes:
        side = int(np.clip(1.68 * h, 68, 720))
        l = int(np.clip(x - side / 2, 0, 1280 - side))
        t = int(np.clip(y - side / 2, 0, 720 - side))
        out.append(
            [
                cv2.resize(
                    f[t : t + side, l : l + side],
                    (256, 256),
                    interpolation=cv2.INTER_CUBIC,
                )
                for f in frames
            ]
        )
    return np.asarray(out)


def read_patches(row):
    body = ms.fetch_range(row)
    expr = "+".join(f"eq(n,{row['skip_frames'] + v})" for v in TIMES)
    cmd = [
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
        f"select='{expr}',scale=1280:720:flags=area",
        "-vsync",
        "0",
        "-frames:v",
        str(len(TIMES)),
        "-threads",
        "1",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    raw = subprocess.run(
        cmd, input=ms.unpack_h264(body), stdout=subprocess.PIPE, timeout=75, check=True
    ).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(len(TIMES), 720, 1280, 3)
    return patches(frames, row["boxes"])


def normalized(z):
    if not torch.is_tensor(z):
        z = z.pooler_output
    z = torch.nn.functional.normalize(z.float(), dim=-1)
    if not torch.isfinite(z).all():
        raise RuntimeError("Invalid features")
    return z.cpu().half()


@torch.inference_mode()
def encode(net, crops):
    batch = (
        torch.from_numpy(crops).flatten(0, 1).permute(0, 3, 1, 2).cuda().half() / 127.5
        - 1
    )
    z = torch.cat(
        [normalized(net.get_image_features(pixel_values=x)) for x in batch.split(48)]
    )
    return z.reshape(len(crops), len(TIMES), -1)


def extract(net, split, dest=Path("semantic")):
    dest.mkdir(exist_ok=True)
    rows = json.loads(Path(split + ".json").read_text())
    todo = [r for r in rows if not (dest / (r["range_sha256"] + ".pt")).exists()]
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=3) as pool:
        it = iter(todo)
        jobs = [pool.submit(read_patches, next(it)) for _ in range(min(len(todo), 5))]
        for i, r in enumerate(todo, 1):
            crops = jobs.pop(0).result()
            if new := next(it, None):
                jobs.append(pool.submit(read_patches, new))
            feats = encode(net, crops)
            torch.save(feats, dest / (r["range_sha256"] + ".pt"))
            if i <= 2 or i % 20 == 0 or i == len(todo):
                print(
                    split,
                    i,
                    len(todo),
                    round(time.monotonic() - start, 1),
                    feats.shape,
                    flush=True,
                )
    for j in range(0, len(rows), 50):
        data = {
            r["range_sha256"]: torch.load(
                dest / (r["range_sha256"] + ".pt"), weights_only=True
            )
            for r in rows[j : j + 50]
        }
        torch.save(data, dest / f"{split}{j}.pt")


def networks():
    from transformers import AutoModel, AutoTokenizer

    net = (
        AutoModel.from_pretrained(MODEL, revision=REV, dtype=torch.float16)
        .eval()
        .cuda()
    )
    return net, AutoTokenizer.from_pretrained(MODEL, revision=REV)


if __name__ == "__main__":
    import sys

    from meva_siglip_prompts import captions

    cv2.setNumThreads(1)
    encoder, tokenizer = networks()
    torch.save(captions(encoder, tokenizer), "captions.pt")
    for mode in sys.argv[1:]:
        extract(encoder, mode)
