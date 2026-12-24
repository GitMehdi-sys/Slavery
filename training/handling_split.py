"""Freeze a camera-disjoint MEVA handling experiment. No waste labels are inferred."""

import json
import random
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "outputs" / "handling"
GROUPS = {
    "set_down_object": "put_down",
    "pick_up_object": "pick_up",
    "heavy_carry": "carry",
    "text_on_phone": "other",
    "open_facility_door": "other",
    "sit_down": "other",
    "stand_up": "other",
}
TEST_CAM = {"G421", "G331", "G506", "G508", "G341"}
VAL_CAM = {"G638", "G336", "G301", "G436", "G424"}


def partition(row):
    name = row["recording"]
    cam = name[-4:]
    day = name[8:10]
    if day == "15" and cam in TEST_CAM:
        return "test"
    if day == "13" and cam in VAL_CAM:
        return "val"
    if day in {"05", "07", "09", "11", "12"} and cam not in TEST_CAM | VAL_CAM:
        return "train"
    return None


def choose(rows):
    rng = random.Random(721)
    pools = defaultdict(list)
    for r in rows:
        key = partition(r)
        if (
            not key
            or r["label"] not in GROUPS
            or not 100 <= r["center"] < 8880
            or r["height"] < 45
        ):
            continue
        pools[key, GROUPS[r["label"]]].append(r)
    used = defaultdict(list)
    result = []
    for split, limit in [("train", 60), ("val", 8), ("test", 18)]:
        for label in ("carry", "put_down", "pick_up", "other"):
            selected = 0
            group = pools[split, label]
            rng.shuffle(group)
            for r in sorted(group, key=lambda x: -min(160, x["height"])):
                if any(abs(c - r["center"]) <= 180 for c in used[r["recording"]]):
                    continue
                used[r["recording"]].append(r["center"])
                result.append(
                    {
                        "split": split,
                        "recording": r["recording"],
                        "center": r["center"],
                        "event": r["event"],
                        "source": r["label"],
                        "label": label,
                    }
                )
                selected += 1
                if selected >= limit:
                    break
    return result


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = ROOT / "handling_windows.json"
    if manifest.exists():
        data = json.loads(manifest.read_text())
    else:
        data = choose(
            json.loads((ROOT / "outputs/meva_scale/available.json").read_text())
        )
    for split in ["train", "val", "test"]:
        part = [x for x in data if x["split"] == split]
        print(
            split,
            Counter(x["label"] for x in part),
            len({x["recording"] for x in part}),
            Counter(x["recording"][-4:] for x in part),
        )
    (OUT / "plan.json").write_text(json.dumps(data))
    (OUT / "sources.json").write_text(
        json.dumps(
            [
                {
                    key: r[key]
                    for key in ("recording", "center", "range_sha256")
                    if key in r
                }
                for r in data
            ]
        )
    )
