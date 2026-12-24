"""Prepare unlabeled public clip ranges and proposal coordinates for the SigLIP run."""

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import meva_swin_features as video
import torch


def prepare(folder, cache):
    folder.mkdir(parents=True, exist_ok=True)
    with ZipFile(folder / "public.zip", "w", ZIP_DEFLATED) as output:
        for name in [
            "meva_stream.py",
            "meva_siglip_features.py",
            "meva_siglip_prompts.py",
        ]:
            output.write(video.ROOT / name, name)
        for split in ["train", "val", "test"]:
            rows = video.records(split)
            inputs = torch.load(
                cache / (split + ".pt"), weights_only=True, map_location="cpu"
            )
            geometry = video.index("regions") if split == "train" else {}
            clean = []
            for row in rows:
                key = row["range_sha256"]
                boxes = inputs[key][0][:, :3].tolist()
                if split == "train":
                    gt = geometry[key]
                    boxes.append(list(map(float, video.actor(gt["boxes"], gt["size"]))))
                clean.append(
                    dict(
                        {
                            k: row[k]
                            for k in (
                                "range_sha256",
                                "recording",
                                "skip_frames",
                                "file_size",
                                "offset",
                                "etag",
                                "length",
                            )
                        },
                        boxes=boxes,
                    )
                )
            output.writestr(split + ".json", json.dumps(clean))


if __name__ == "__main__":
    prepare(Path("training/outputs/meva_siglip"), Path("training/outputs/meva_swin"))
