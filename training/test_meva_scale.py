"""Offline tests for the larger, recording-disjoint MEVA experiment."""

import json
import struct
import unittest
from collections import Counter
from pathlib import Path

import meva_ranges as ranges
import numpy as np
import torch
from meva_scale_extract import tracks_to_crops
from meva_scale_fit import TemporalHead, clip_logits, focused_loss
from meva_scale_tracks import associate, context, interpolate
from torchvision.models.video import swin3d_t


class ScaleTests(unittest.TestCase):
    def test_checked_in_samples(self):
        rows = json.loads(Path(__file__).with_name("meva_scale.json").read_text())
        self.assertEqual(
            Counter(r["split"] for r in rows), {"train": 2500, "val": 40, "test": 80}
        )
        self.assertEqual(len({r["range_sha256"] for r in rows}), len(rows))
        held = [r for r in rows if r["split"] != "train"]
        self.assertEqual(len({r["recording"] for r in held}), 120)
        self.assertTrue(
            all(len(r["track"]) == 8 and len(r["range_sha256"]) == 64 for r in rows)
        )
        self.assertEqual(
            set(Counter(r["label"] for r in held if r["split"] == "test").values()), {8}
        )
        self.assertFalse(
            {r["recording"][:10] for r in held}
            & {r["recording"][:10] for r in rows if r["split"] == "train"}
        )

    def test_chunk_index(self):
        chunks = b"".join(
            struct.pack("<4sIII", b"00dc", 16 if i % 30 == 0 else 0, 4 + 12 * i, 3)
            for i in range(180)
        )
        data = b"idx1" + struct.pack("<I", len(chunks)) + chunks
        index = ranges.parse(data, 100 + 180 * 12 + len(data), "tag")
        row = ranges.locate({"center": 93}, index)
        self.assertEqual(row["skip_frames"], 5)
        self.assertEqual(row["offset"], 100 + 60 * 12)
        self.assertEqual(row["length"], (93 + 28 + 5 - 60) * 12)
        with self.assertRaises(ValueError):
            ranges.parse(data[:-4], 4400, "tag")
        with self.assertRaises(ValueError):
            ranges.locate({"center": 7}, index)

    def test_track_survives_single_missed_frame(self):
        boxes = [
            [[i * 4, 0, i * 4 + 24, 60, 0.91, 0]] if i != 3 else [] for i in range(8)
        ]
        linked = associate(boxes)
        self.assertEqual(len(linked), 1)
        self.assertEqual(len(associate(boxes, False)), 2)
        path = interpolate(linked[0], 8)
        self.assertEqual(path[3, 0], 12)
        self.assertTrue(np.all(np.diff(path[:, 0]) > 0))

    def test_context_and_assignment(self):
        hits = [
            [
                [5, 0, 20, 80, 0.92, 0],
                [10, 10, 20, 20, 0.6, 67],
                [50, 10, 110, 70, 0.89, 2],
            ]
        ] * 8
        linked = associate(hits)
        self.assertEqual(len(linked), 1)
        track = interpolate(linked[0], 8)
        ctx = context(track, hits)
        self.assertEqual(ctx[3], 0.6)
        self.assertEqual(ctx[1], 0)
        self.assertTrue(0 < ctx[0] < 0.89)
        self.assertEqual(
            tuple(
                clip_logits(torch.ones(1, 10), torch.ones(1), torch.tensor([ctx])).shape
            ),
            (3, 10),
        )

    def test_cropping(self):
        frames = torch.full((8, 128, 256, 3), 118, dtype=torch.uint8)
        clips = tracks_to_crops(
            frames, [[[0, 1, 45, 87]] * 8, [[140, 20, 255, 128]] * 8]
        )
        self.assertEqual(tuple(clips.shape), (2, 3, 8, 160, 160))
        self.assertTrue((clips == 118).all())

    def test_gradient_updates_attention(self):
        base = swin3d_t(weights=None)
        model = TemporalHead(base)
        x = torch.randn(4, 4, 5, 5, 768)
        loss = focused_loss(model(x), torch.tensor([0, 4, 7, 9]), torch.ones(10))
        loss.backward()
        for block in model.stage:
            self.assertGreater(float(block.attn.qkv.weight.grad.norm()), 0)
        self.assertIsNone(base.features[-1][0].attn.qkv.weight.grad)


if __name__ == "__main__":
    unittest.main()
