"""Local verification and metrics. Test labels are only used here."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from media_audit import write_json
from meva_scale_fit import LABELS
from meva_scale_index import OUT, old, prior
from meva_scale_tracks import BAGS, VEHICLES, associate, iou

MAPPING = {"person": (0,), "vehicle": VEHICLES, "bag": BAGS, "bicycle": (1,)}


def audit_detection(truth, det):
    out = {}
    for which in ("baseline", "enhanced"):
        total = Counter()
        matched = Counter()
        tracks = Counter()
        for tag, record in det.items():
            frames = record[which]
            people = defaultdict(dict)
            for i, frame in enumerate(frames):
                boxes = [
                    (key, label, np.array(box, float))
                    for t, key, label, *box in truth[tag]
                    if t == i
                    and label in MAPPING
                    and box[3] > box[1]
                    and box[2] > box[0]
                ]
                used = set()
                for key, label, rect in boxes:
                    total[label] += 1
                    if label == "person":
                        people[key][i] = rect
                for d in sorted(frame, key=lambda r: -r[4]):
                    if d[4] < 0.25:
                        continue
                    candidates = [
                        (iou(np.array(d), box), key, label)
                        for key, label, box in boxes
                        if key not in used and int(d[5]) in MAPPING[label]
                    ]
                    if candidates:
                        spatial, key, label = max(candidates)
                        if spatial >= 0.5:
                            matched[label] += 1
                            used.add(key)
            for velocity in [False, True]:
                linked = associate(frames, velocity)
                hits = []
                for key, boxes in people.items():
                    if len(boxes) < 3:
                        continue
                    for idx, track in enumerate(linked):
                        count = sum(
                            t in boxes and iou(boxes[t], r) >= 0.5 for t, r in track
                        )
                        if count:
                            hits.append((count, key, idx))
                used_gt = set()
                used_pred = set()
                for count, key, idx in sorted(hits, reverse=True):
                    if key in used_gt or idx in used_pred:
                        continue
                    used_gt.add(key)
                    used_pred.add(idx)
                    tracks["velocity" if velocity else "iou"] += count
            tracks["eligible_boxes"] += sum(
                len(boxes) for boxes in people.values() if len(boxes) >= 3
            )
        out[which] = {
            "total": dict(total),
            "matched": dict(matched),
            "single_track_matches": dict(tracks),
        }
    return out


def summary(rows, results, field):
    if len(rows) != len(results) or len({r["recording"] for r in rows}) != len(rows):
        raise ValueError("Incomplete or repeated evaluation recording")
    matrix = np.zeros((10, 10), dtype=int)
    for r, entry in zip(rows, results, strict=True):
        src = entry["source"]
        if (
            r["recording"] != src["recording"]
            or r["center"] != src["center"]
            or "label" in src
        ):
            raise ValueError("Mismatched example or unexpected label")
        if (
            not np.isfinite(entry["scores"]).all()
            or LABELS[int(np.argmax(entry["scores"]))] != entry["predicted"]
        ):
            raise ValueError("Invalid prediction")
        matrix[LABELS.index(r["label"]), LABELS.index(entry[field])] += 1
    denom = matrix.sum(0) + matrix.sum(1)
    return {
        "correct": int(matrix.trace()),
        "count": len(rows),
        "accuracy": matrix.trace() / len(rows),
        "macro_f1": float(np.mean(2 * matrix.diagonal() / denom.clip(1))),
        "matrix": matrix.tolist(),
        "correct_by_class": dict(zip(LABELS, matrix.diagonal().tolist(), strict=True)),
    }


def check_train(split, training):
    if {(r["recording"], r["event"], r["center"], r["label"]) for r in training} != {
        (r["recording"], r["event"], r["center"], r["label"]) for r in split["train"]
    }:
        raise ValueError("Unexpected training events")
    previous = prior()
    used = defaultdict(list)
    for r in training:
        t = r["center"]
        name = r["recording"]
        if any(a - 28 <= t <= b + 28 for a, b in previous.get(name, [])):
            raise ValueError("Earlier event overlap")
        if any(abs(other - t) < 60 for other in used[name]):
            raise ValueError("Overlapping training clips")
        used[name].append(t)
    if len({r["range_sha256"] for r in training}) != len(training):
        raise ValueError("Repeated training video range")
    held = split["val"] + split["test"]
    if {r["recording"] for r in held} & (set(used) | set(previous)):
        raise ValueError("Previously seen evaluation recording")
    if {r["recording"][:10] for r in training} & {r["recording"][:10] for r in held}:
        raise ValueError("Repeated training day")


def main():
    load = lambda name: json.loads((OUT / (name + ".json")).read_text())
    split = load("split")
    training = load("training")
    check_train(split, training)
    selection = load("selection")
    if (
        selection["sha256"]
        != hashlib.sha256((OUT / "tuned.pt").read_bytes()).hexdigest()
    ):
        raise ValueError("Mismatched checkpoint")
    report = {
        "selection": selection,
        "training_recordings": len({r["recording"] for r in training}),
    }
    manifest = []
    for r in training:
        manifest.append(dict(r, split="train"))
    objects = load("object_labels")
    for split_name in ("val", "test", "comparison"):
        results = load(split_name + "_predictions")
        if split_name == "comparison":
            rows = [
                dict(r, center=r["first_frame"] + 90)
                for r in old("test") + old("reserve")
            ]
        else:
            rows = split[split_name]
        part = {"automatic": summary(rows, results, "predicted")}
        if split_name != "comparison":
            part["given_actor"] = summary(rows, results, "given_actor")
            part["detection"] = audit_detection(objects, load(split_name + "_boxes"))
            for truth, pred in zip(rows, results, strict=True):
                manifest.append(dict(truth, **pred["source"], split=split_name))
        report[split_name] = part
        print(
            split_name,
            part["automatic"]["correct"],
            "of",
            len(rows),
            "macro F1",
            round(part["automatic"]["macro_f1"], 4),
        )
    if len({r["range_sha256"] for r in manifest}) != len(manifest):
        raise ValueError("Duplicate video range")
    write_json(OUT / "report.json", report)
    (Path(__file__).with_name("meva_scale.json")).write_text(
        "[\n"
        + ",\n".join(json.dumps(r, separators=(",", ":")) for r in manifest)
        + "\n]\n"
    )


if __name__ == "__main__":
    main()
