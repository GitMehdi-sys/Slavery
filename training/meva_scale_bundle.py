"""Package the frozen experiment for a CUDA workspace, excluding test labels and video."""

import json
from zipfile import ZIP_DEFLATED, ZipFile

from meva_scale_index import OUT, ROOT
from meva_scale_split import comparison


def package():
    OUT.mkdir(parents=True, exist_ok=True)
    clips = json.loads((ROOT / "meva_scale.json").read_text())
    groups = {k: [] for k in ("train", "val", "test")}
    for r in clips:
        split = r.pop("split")
        if split == "test":
            for key in ("label", "span", "height"):
                r.pop(key, None)
        groups[split].append(r)
    if list(map(len, groups.values())) != [2500, 40, 80]:
        raise ValueError("Unexpected split sizes")
    with ZipFile(OUT / "gpu_bundle.zip", "w", ZIP_DEFLATED) as z:
        for name in [
            "meva_stream",
            "meva_ranges",
            "meva_scale_tracks",
            "meva_scale_extract",
            "meva_scale_eval",
            "meva_scale_fit",
            "meva_scale_run",
        ]:
            z.write(ROOT / (name + ".py"), name + ".py")
        z.writestr("public.json", json.dumps(groups, separators=(",", ":")))
        z.writestr("comparison.json", json.dumps(comparison()))
    return groups


if __name__ == "__main__":
    package()
