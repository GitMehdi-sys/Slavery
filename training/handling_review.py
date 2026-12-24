"""Offline six-second diagnostic. Never sends events, labels identities or assigns points."""

import argparse
import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np
import torch
from handling_model import LABELS, VERSION, aggregate, distances, scores, tracks
from handling_split import OUT
from handling_tracks import TIMES, models, observe


def polygon(vertices):
    points = np.asarray(vertices, dtype=np.float32)
    if (
        points.ndim != 2
        or points.shape[1] != 2
        or len(points) < 3
        or not np.isfinite(points).all()
        or points.min() < 0
        or points.max() > 1
        or not cv2.isContourConvex(points)
    ):
        raise ValueError("Supply a convex polygon in normalized image coordinates")
    return points


def near(person, item):
    # Require a visible wrist to touch or approach the object box.
    h = person[1][3] - person[1][1]
    return {
        k
        for k in (4, 5)
        if person[3][k][2] >= 0.45
        and distances(np.asarray(person[3][k][:2]), [item])[0] <= 0.08 * h
    }


def contact(obs, actor, zone):
    frames = obs["frames"]
    for i in range(6, 13):
        people, things = frames[i]
        for item in things:
            if item[4] < 0.35:
                continue
            matched = [p for p in people if near(p, item)]
            if len(matched) != 1 or matched[0][0] != actor:
                continue
            hand = near(matched[0], item)
            x, y = (item[0] + item[2]) / 2, item[3]
            w, h = obs["shape"]
            if cv2.pointPolygonTest(zone, (x / w, y / h), False) <= 0:
                continue
            radius = max(4, 0.25 * math.hypot(item[2] - item[0], item[3] - item[1]))

            def matches(t, reference=item, x=x, y=y, radius=radius):
                return [
                    b
                    for b in frames[t][1]
                    if b[5] == reference[5]
                    and b[4] >= 0.25
                    and math.hypot((b[0] + b[2]) / 2 - x, b[3] - y) <= radius
                ]

            if any(matches(t) for t in range(i)):
                continue
            # Require one object in the same location for the next second and
            # a visible withdrawal of the same hand on the same track.
            after = [matches(t) for t in range(i, i + 4)]
            if any(len(b) != 1 for b in after):
                continue
            end = after[-1][0]
            post = frames[i + 3][0]
            if any(near(p, end) for p in post):
                continue
            for p in post:
                if p[0] != actor or not all(p[3][k][2] >= 0.45 for k in hand):
                    continue
                if min(
                    distances(np.array(p[3][k][:2]), [end])[0] for k in hand
                ) < 0.18 * (p[1][3] - p[1][1]):
                    continue
                return {
                    "track_id": actor,
                    "actor_box": matched[0][1],
                    "contact_seconds": i / 3,
                    "object_class": int(item[5]),
                    "object_boxes": [b[0][:4] for b in after],
                    "resized_width_height": obs["shape"],
                }
    return None


def review(obs, logits, zone):
    def abstain(reason):
        return {"decision": "abstain", "reason": reason}

    if zone is None:
        return abstain("missing_zone")
    zone = polygon(zone)
    found = tracks(obs)
    if not found:
        return abstain("missing_track")
    if len(found) > 1 and found[1][0] >= 0.8 * found[0][0]:
        return abstain("ambiguous_actor")
    if logits.shape != (len(LABELS),) or not torch.isfinite(logits).all():
        return abstain("invalid_scores")
    top = logits.topk(2)
    if LABELS[int(top.indices[0])] != "put_down":
        return abstain("no_put_down")
    gap = float(top.values[0] - top.values[1])
    if gap < 0.15:
        return abstain("small_score_margin")
    evidence = contact(obs, found[0][1], zone)
    if evidence is None:
        return abstain("incomplete_object_evidence")
    return {
        "decision": "human_review_only",
        "observation": "possible_put_down",
        "uncalibrated_margin": gap,
        "evidence": evidence,
    }


def sample(video):
    if not video.is_file():
        raise ValueError("Local file required")
    cap = cv2.VideoCapture(str(video.resolve()))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or not 3 <= fps <= 120:
            raise ValueError("Expected a constant frame rate from 3 to 120 fps")
        indices = {round((k + 90) * fps / 30) for k in TIMES}
        frames = []
        for i in range(max(indices) + 1):
            if not cap.grab():
                raise ValueError("Video must include the frame at six seconds")
            if i in indices:
                ok, frame = cap.retrieve()
                if not ok:
                    raise ValueError("Video decode failed")
                frames.append(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        return torch.from_numpy(np.stack(frames))
    finally:
        cap.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--zone", type=json.loads, required=True)
    parser.add_argument("--model-dir", type=Path, default=OUT / "model")
    args = parser.parse_args()
    zone = polygon(args.zone)
    model = args.model_dir / "handling.pt"
    digest = hashlib.sha256(model.read_bytes()).hexdigest()
    selection = json.loads((args.model_dir / "selection.json").read_text())
    if digest != selection["checkpoint_sha256"]:
        raise ValueError("Unexpected checkpoint digest")
    state = torch.load(model, weights_only=True, map_location="cpu")
    if state["version"] != VERSION or state["labels"] != LABELS:
        raise ValueError("Unexpected model version")
    frames = sample(args.video)
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    obs = observe(*models(), frames.to(device), device=device)
    logits = scores(state["heads"], torch.tensor(aggregate(obs), dtype=torch.float32))
    result = review(obs, logits, zone)
    print(json.dumps({"checkpoint_sha256": digest, **result}, allow_nan=False))


if __name__ == "__main__":
    main()
