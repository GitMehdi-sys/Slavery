"""Build a new MEVA sample from Kitware activities, geometry and object types."""

import ast
import collections
import json
import re
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs" / "meva_scale"
REV = "421841a75577b697c314e952e585aecbb1b99e17"
SOURCE = f"https://gitlab.kitware.com/api/v4/projects/meva%2Fmeva-data-repo/repository/archive.tar.gz?sha={REV}&path=annotation%2FDIVA-phase-2%2FMEVA%2Fkitware-meva-training"


def old(key):
    return json.loads((ROOT / f"meva_{key}.json").read_text())


LABELS = {
    r["source_action"]: r["label"]
    for r in old("actions")
    if r["source_action"].startswith("person_")
}
GEO = re.compile(rb"'g0': '(\d+) (\d+) (\d+) (\d+)'.*?'id1': (\d+).*?'ts0': (\d+)")
PERSON = re.compile(rb"'cset3': \{'person': 1\.0\}, 'id1': (\d+)")


def candidates(tag, items):
    if not re.fullmatch(
        r"2018-03-\d\d(?:\.\d\d-\d\d-\d\d){2}\.(?:admin|bus|hospital|school)\.G\d{3}",
        tag,
    ):
        return []
    if not all(k in items for k in ("activities", "geom", "types")):
        return []
    people = {int(x) for x in PERSON.findall(items["types"])}
    if not people:
        return []
    acts = []
    relevant = collections.defaultdict(set)
    for line in items["activities"].splitlines():
        if not any(s.encode() in line for s in LABELS):
            continue
        event = ast.literal_eval(line[2:].decode())["act"]
        label = LABELS.get(next(iter(event["act2"])))
        if (
            label is None
            or event.get("src_status", "good") != "good"
            or len(event["timespan"]) != 1
        ):
            continue
        start, end = event["timespan"][0]["tsr0"]
        center = (start + end) // 2
        ids = [v["id1"] for v in event["actors"] if v["id1"] in people]
        if center < 32 or not ids:
            continue
        for i in ids:
            relevant[i].update(range(center - 36, center + 37))
        acts.append((event["id2"], label, start, end, center, ids))
    if not acts:
        return []
    track = collections.defaultdict(dict)
    for line in items["geom"].splitlines():
        match = GEO.search(line)
        if not match:
            continue
        i = int(match[5])
        if i not in relevant or int(match[6]) not in relevant[i]:
            continue
        track[i][int(match[6])] = list(map(int, match.groups()[:4]))
    out = []
    for event, label, start, end, center, ids in acts:
        options = []
        for i in ids:
            if not track[i]:
                continue
            near = min(track[i], key=lambda t: abs(t - center))
            l, t, r, b = track[i][near]
            if abs(near - center) <= 12 and b - t >= 26 and r > l:
                options.append((b - t, i))
        if not options:
            continue
        height, actor = max(options)
        points = []
        for step in [-28, -20, -12, -4, 4, 12, 20, 28]:
            f = min(track[actor], key=lambda t: abs(t - center - step))
            points.append(track[actor][f])
        out.append(
            {
                "recording": tag,
                "event": event,
                "label": label,
                "span": [start, end],
                "center": center,
                "track": points,
                "height": height,
            }
        )
    return out


def read_archive(path):
    tag = None
    items = {}
    with tarfile.open(path, "r|gz", bufsize=1024 * 1024) as tar:
        for f in tar:
            if not f.isfile() or not f.name.endswith(
                (".types.yml", ".geom.yml", ".activities.yml")
            ):
                continue
            name, kind, _ = Path(f.name).name.rsplit(".", 2)
            if name != tag:
                if tag:
                    yield from candidates(tag, items)
                items = {}
                tag = name
            items[kind] = tar.extractfile(f).read()
        if tag:
            yield from candidates(tag, items)


def prior():
    used = collections.defaultdict(list)
    for key in ["actions", "extra", "more", "test", "reserve", "pilot"]:
        for r in old(key):
            used[r["recording"]].append((r["first_frame"], r["first_frame"] + 179))
    for r in old("examples"):
        used[r["recording"]].append((r["frame"] - 36, r["frame"] + 36))
    return used


def fresh(rows):
    used = prior()
    keep = []
    for r in rows:
        if any(
            a - 28 <= r["center"] <= b + 28 for a, b in used.get(r["recording"], [])
        ):
            continue
        keep.append(r)
    return keep


if __name__ == "__main__":
    rows = fresh(read_archive(OUT / "kitware.tgz"))
    print("Events", len(rows), "recordings", len({r["recording"] for r in rows}))
    print(sorted(LABELS.values()))
    for d in sorted({r["recording"][:10] for r in rows}):
        available = [r for r in rows if r["recording"].startswith(d)]
        counts = collections.Counter(r["label"] for r in available)
        print(
            d,
            len(available),
            len({r["recording"] for r in available}),
            [counts[k] for k in sorted(LABELS.values())],
        )
    (OUT / "available.json").write_text(json.dumps(rows))
