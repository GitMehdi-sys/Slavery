"""Build an annotation-only object recall audit for unseen MEVA recordings."""

import ast
import json
import tarfile
from pathlib import Path

from meva_ranges import OFFSETS
from meva_scale_index import GEO, OUT


def audit_labels(rows):
    selected = {r["recording"]: r for r in rows}
    if len(selected) != len(rows):
        raise ValueError("One clip per held-out recording required")
    types = {}
    boxes = {}
    with tarfile.open(OUT / "kitware.tgz", "r|gz", bufsize=2**20) as tar:
        for f in tar:
            if not f.isfile() or not f.name.endswith((".types.yml", ".geom.yml")):
                continue
            tag, kind, _ = Path(f.name).name.rsplit(".", 2)
            if tag not in selected:
                continue
            data = tar.extractfile(f).read()
            if kind == "types":
                items = [
                    ast.literal_eval(line[2:].decode())["types"]
                    for line in data.splitlines()
                    if b"'types':" in line
                ]
                types[tag] = {v["id1"]: next(iter(v["cset3"])) for v in items}
            else:
                wanted = {
                    selected[tag]["center"] + dt: i for i, dt in enumerate(OFFSETS)
                }
                boxes[tag] = []
                for line in data.splitlines():
                    m = GEO.search(line)
                    if not m or int(m[6]) not in wanted:
                        continue
                    boxes[tag].append(
                        [wanted[int(m[6])], int(m[5]), *map(int, m.groups()[:4])]
                    )
    return {
        tag: [[i, actor, types[tag].get(actor), *box] for i, actor, *box in boxes[tag]]
        for tag in selected
    }


if __name__ == "__main__":
    split = json.loads((OUT / "split.json").read_text())
    found = audit_labels(split["val"] + split["test"])
    print(len(found), "recordings", sum(map(len, found.values())), "boxes")
    (OUT / "object_labels.json").write_text(json.dumps(found, separators=(",", ":")))
