"""Offline checks for the ten-action Video Swin experiment."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import meva_swin as clf
import meva_swin_features as video
import numpy as np
import torch


class VideoTests(unittest.TestCase):
    def test_recording_and_day_separation(self):
        train, val, test, extra = map(video.records, ["train", "val", "test", "extra"])
        self.assertEqual(list(map(len, (train, val, test, extra))), [214, 20, 69, 556])
        self.assertEqual(clf.old.pose.test_rows(), test)
        days = {r["recording"][:10] for r in train + extra}
        self.assertFalse(days & {r["recording"][:10] for r in val + test})
        self.assertEqual(
            {r["range_sha256"] for r in train}, set(video.index("regions"))
        )
        self.assertEqual(len({r["range_sha256"] for r in train + val + test}), 303)
        self.assertFalse(
            {r["recording"] for r in train + val + extra}
            & {r["recording"] for r in test}
        )

    def test_reject_held_out_annotations(self):
        with self.assertRaises(ValueError):
            clf.training_match(video.records("val"), None)

    def test_annotated_view_cannot_enter_test_features(self):
        row = video.records("test")[0]
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(video, "records", return_value=[row]),
        ):
            path = Path(d)
            bad = {row["range_sha256"]: (torch.ones(1, 5), torch.ones(2, 2, 1024))}
            torch.save(bad, path / "test.pt")
            with self.assertRaises(ValueError):
                clf.load(path, "test")

    def test_crop_boundary(self):
        frames = np.ones((16, 720, 1280, 3), dtype=np.uint8)
        for x, y, h in [(0, 0, 32), (1279, 719, 900)]:
            self.assertEqual(video.crop(frames, x, y, h).shape, (16, 224, 224, 3))

    def test_temporal_pair_and_padding(self):
        self.assertEqual(clf.targets([]).dtype, torch.long)
        torch.manual_seed(9)
        n = 30
        x = torch.randn(n, 3, 2, 1024)
        b = torch.ones(n, 3, 5)
        b[:, 2] = 0
        cost = torch.tensor([[0.0, 1.4, 10]]).repeat(n, 1)
        y = torch.arange(n) % 10
        clf_model = clf.learn(b, x, x[:, 0], y, cost, x[:0, 0], y[:0])
        z = clf.blocks(clf_model, b, x)
        self.assertEqual(tuple(z.shape), (n, 7, 10))
        self.assertTrue(torch.isfinite(z).all())
        x[:, 2] *= -5000
        torch.testing.assert_close(z, clf.blocks(clf_model, b, x))
        signed = clf_model["actor"]["signed"]
        torch.testing.assert_close(signed[:, clf.INV], -signed)
        weights = clf.choose(z, y)
        self.assertAlmostEqual(float(weights.sum()), 1, places=5)
        self.assertTrue((weights >= 0).all())


if __name__ == "__main__":
    unittest.main()
