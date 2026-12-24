"""Reserve new recordings by day, then select nonoverlapping public activity clips."""

import json
import random
from collections import Counter, defaultdict

from meva_scale_index import LABELS, OUT, prior


def held(rows, n, rng):
    # Bipartite matching gives each label n distinct recordings, without reusing a video.
    choices = defaultdict(dict)
    for r in sorted(rows, key=lambda r: r["height"]):
        choices[r["label"]][r["recording"]] = r
    assigned = {}

    def match(label, seen):
        for name in sorted(choices[label], key=lambda k: -choices[label][k]["height"]):
            if name in seen:
                continue
            seen.add(name)
            if name not in assigned or match(assigned[name], seen):
                assigned[name] = label
                return True
        return False

    for _ in range(n):
        for label in sorted(
            LABELS.values(), key=lambda k: len(choices[k]), reverse=True
        ):
            if not match(label, set()):
                raise ValueError(f"Cannot allocate {label}")
    result = [choices[label][name] for name, label in assigned.items()]
    rng.shuffle(result)
    return result


def split(rows, limit=2500):
    rng = random.Random(951)
    previous = prior()
    eligible = lambda day: [
        r
        for r in rows
        if r["recording"][8:10] == day
        and r["recording"] not in previous
        and r["center"] <= 8930
    ]
    val = held(eligible("13"), 4, rng)
    test = held(eligible("15"), 8, rng)
    train = [
        r
        for r in rows
        if r["recording"][8:10] in {"05", "07", "09", "11", "12"}
        and r["center"] <= 8930
    ]
    classes = defaultdict(list)
    for r in train:
        classes[r["label"]].append(r)
    # Mix different recordings and actor sizes. Rare actions get first pick.
    for group in classes.values():
        group.sort(key=lambda r: min(r["height"], 230) * rng.uniform(0.6, 1.3))
    selected = []
    used = defaultdict(list)
    while len(selected) < limit and any(classes.values()):
        for name in sorted(classes, key=lambda k: len(classes[k])):
            while classes[name] and len(selected) < limit:
                r = classes[name].pop()
                centers = used[r["recording"]]
                if any(abs(c - r["center"]) < 60 for c in centers):
                    continue
                centers.append(r["center"])
                selected.append(r)
                break
    rng.shuffle(selected)
    result = {"train": selected, "val": val, "test": test}
    for key, part in result.items():
        print(
            key,
            len(part),
            len({r["recording"] for r in part}),
            Counter(r["label"] for r in part),
        )
    return result


def comparison():
    from meva_scale_index import old

    result = []
    for row in old("test") + old("reserve"):
        item = {
            k: row[k]
            for k in [
                "recording",
                "range_sha256",
                "file_size",
                "offset",
                "length",
                "etag",
            ]
        }
        item["first_frame"] = row["first_frame"] + 62
        item["skip_frames"] = row["skip_frames"] + 62
        item["center"] = row["first_frame"] + 90
        result.append(item)
    return result


if __name__ == "__main__":
    result = split(json.loads((OUT / "available.json").read_text()))
    (OUT / "split.json").write_text(json.dumps(result, separators=(",", ":")))
    # Strip test labels and metadata used in sampling before any remote processing.
    for r in result["test"]:
        del r["label"]
        del r["span"]
    (OUT / "public.json").write_text(json.dumps(result, separators=(",", ":")))
    (OUT / "comparison.json").write_text(json.dumps(comparison()))
