"""Anonymous within-clip association and context from nearby objects."""

import numpy as np
import torch
from torch.nn import functional as F

VEHICLES = (2, 3, 5, 7)
BAGS = (24, 26, 28)
SEATS = (13, 56, 57)
PHONE = (67,)


def center(box):
    return (box[:2] + box[2:4]) / 2


def size(box):
    return max(10.0, float(box[3] - box[1]))


def iou(a, b):
    overlap = np.maximum(
        0, np.minimum(a[2:4], b[2:4]) - np.maximum(a[:2], b[:2])
    ).prod()
    area = np.maximum(0, a[2:4] - a[:2]).prod() + np.maximum(0, b[2:4] - b[:2]).prod()
    return float(overlap / max(1.0, area - overlap))


def associate(detections, velocity=True):
    tracks = []
    for t, frame in enumerate(detections):
        people = [
            np.asarray(d, float)
            for d in frame
            if int(d[5]) == 0 and d[4] >= 0.16 and d[3] - d[1] >= 18
        ]
        candidates = []
        for i, track in enumerate(tracks):
            last, box = track[-1]
            dt = t - last
            if dt > (3 if velocity else 1):
                continue
            pred = box.copy()
            if velocity and len(track) > 1:
                previous, prior = track[-2]
                shift = (center(box) - center(prior)) / (last - previous)
                pred[:4] += np.tile(shift * dt * 0.8, 2)
            for j, obj in enumerate(people):
                overlap = iou(pred, obj)
                error = np.linalg.norm(center(pred) - center(obj)) / max(
                    size(pred), size(obj)
                )
                scale = abs(np.log(size(obj) / size(pred)))
                if velocity:
                    if (error > 0.46 + 0.08 * dt and overlap < 0.12) or scale > 0.85:
                        continue
                    cost = (
                        error
                        + 0.36 * scale
                        - 0.42 * overlap
                        + 0.09 * dt
                        - 0.15 * obj[4]
                    )
                else:
                    if overlap < 0.25:
                        continue
                    cost = -overlap
                candidates.append((float(cost), i, j))
        used = set()
        taken = set()
        for _, i, j in sorted(candidates):
            if i not in used and j not in taken:
                tracks[i].append((t, people[j]))
                used.add(i)
                taken.add(j)
        for j, p in enumerate(people):
            if j not in taken and p[4] >= 0.25:
                tracks.append([(t, p)])
    return tracks


def interpolate(track, count):
    t = np.array([j for j, _ in track])
    coords = np.stack([b[:4] for _, b in track])
    return np.stack([np.interp(np.arange(count), t, c) for c in coords.T], axis=-1)


def context(boxes, detections):
    evidence = np.zeros(4)
    for frame, rect in zip(detections, boxes, strict=True):
        for row in frame:
            obj = np.asarray(row, float)
            for i, labels in enumerate((VEHICLES, BAGS, SEATS, PHONE)):
                if int(obj[5]) not in labels:
                    continue
                # Edge gaps capture standing beside an object as well as carrying one.
                gap = np.maximum(
                    0, np.maximum(obj[:2] - rect[2:4], rect[:2] - obj[2:4])
                )
                weight = np.exp(-np.linalg.norm(gap) / (0.3 * size(rect)))
                evidence[i] = max(evidence[i], obj[4] * weight)
    return evidence.tolist()


def candidates(detections, video):
    count, h, w = video.shape[:3]
    tracks = associate(detections)
    items = []
    for tr in tracks:
        if len(tr) < 2 or min(abs(i - (count - 1) / 2) for i, _ in tr) > 2:
            continue
        coords = interpolate(tr, count)
        score = np.mean([b[4] for _, b in tr])
        height = np.median(coords[:, 3] - coords[:, 1])
        travel = np.linalg.norm(center(coords[0]) - center(coords[-1])) / height
        quality = score * (0.4 + 0.6 * len(tr) / count) * min(height / 120, 1.5) ** 0.35
        quality *= 1 + 0.25 * min(travel, 1.0)
        items.append((float(quality), coords.tolist(), context(coords, detections)))
    items.sort(key=lambda p: -p[0])
    if not items:
        # Fallback is based solely on pixel change.
        frames = F.interpolate(
            video.permute(0, 3, 1, 2).float(), (90, 160), mode="area"
        ).mean(1)
        delta = frames.diff(dim=0).abs().mean(0)
        pos = int(F.avg_pool2d(delta[None], 11, stride=1, padding=5).argmax())
        x = (pos % 160 + 0.5) * w / 160
        y = (pos // 160 + 0.5) * h / 90
        rect = [x - w * 0.1, y - h * 0.18, x + w * 0.1, y + h * 0.18]
        items = [(0.1, [rect] * count, [0.0] * 4)]
    return items[:8]


@torch.inference_mode()
def detect(detector, video, resolution):
    # Use the same frame indices and confidence floor in both detector runs.
    h, w = video.shape[1:3]
    rh, rw = (
        max(32, round(resolution * side / max(h, w) / 32) * 32) for side in (h, w)
    )
    batch = (
        F.interpolate(
            video.permute(0, 3, 1, 2).float(),
            (rh, rw),
            mode="bilinear",
            align_corners=False,
        )
        / 255
    )
    predictions = detector.predict(
        batch.contiguous(),
        imgsz=resolution,
        device=0,
        half=True,
        verbose=False,
        conf=0.12,
        max_det=60,
        save=False,
        stream=False,
    )
    out = []
    for r in predictions:
        det = r.boxes.data[:, :6].float().cpu().numpy()
        det[:, :4] *= [w / rw, h / rh, w / rw, h / rh]
        out.append(det.tolist())
    return out
