"""Offline tests for the moving-region classifier."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import meva_regions as regions
import numpy as np
import torch


class RegionTests(unittest.TestCase):
    def test_geometry_is_training_only(self):
        data = json.loads(regions.TARGETS.read_text())
        rows = regions.pose.read_index()
        train = [r for r in rows if r["split"] == "train"]
        val = [r for r in rows if r["split"] == "val"]
        self.assertEqual(set(data), {r["range_sha256"] for r in train})
        self.assertEqual(len(data), 214)
        self.assertFalse(set(data).intersection(r["range_sha256"] for r in val + regions.pose.test_rows()))
        for item in data.values():
            self.assertRegex(item["geometry_sha256"], r"^[a-f0-9]{64}$")
            self.assertTrue(item["boxes"])
            for x, y, u, v in item["boxes"]:
                self.assertTrue(0 <= x < u <= item["size"][0] and 0 <= y < v <= item["size"][1])
        with self.assertRaises(ValueError):
            regions.targets(rows, None)

    def test_still_frames_and_motion_near_edges(self):
        frames = np.zeros((len(regions.TIMES), 720, 1280, 3), np.uint8)
        boxes = regions.motion_boxes(frames)
        crops = regions.regions(frames, boxes)
        self.assertEqual(crops.shape, (regions.COUNT, len(frames), 160, 160, 3))
        self.assertEqual(int(regions.temporal(crops, boxes).count_nonzero()), 0)
        self.assertEqual(regions.valid(torch.from_numpy(boxes)[None]).sum().item(), 1)
        frames[5:8, :40, :40] = 255
        frames[5:8, -40:, -40:] = 255
        boxes = regions.motion_boxes(frames)
        self.assertGreaterEqual((boxes[:, 3] > 0).sum(), 2)
        flow = regions.temporal(regions.regions(frames, boxes), boxes)
        self.assertGreater(int(flow.count_nonzero()), 0)
        self.assertTrue(torch.isfinite(flow).all())

    def test_reverse_is_involution_and_swaps_direction(self):
        flow = torch.rand(5, regions.COUNT, 352)
        flipped = regions.reverse(flow)
        torch.testing.assert_close(regions.reverse(flipped), flow)
        torch.testing.assert_close(regions.direction(flipped), regions.direction(flow)[:, :, regions.INVERSE])

    def test_cache_resumes_without_redownloading_and_rejects_incompatible_data(self):
        row = regions.pose.read_index()[0]
        features = (torch.ones(6, 4), torch.ones(6, 352), torch.ones(512), torch.ones(6, 512))
        with tempfile.TemporaryDirectory() as root, patch("builtins.print"):
            cache = Path(root)
            with (
                patch.object(regions.focus, "image_encoder"),
                patch.object(regions.ms, "fetch_range", return_value=b"test") as fetch,
                patch.object(regions, "decode"),
                patch.object(regions, "encode", return_value=features),
            ):
                regions.extract([row], cache)
                fetch.assert_called_once()
            with (
                patch.object(regions.ms, "fetch_range", side_effect=AssertionError),
                patch.object(regions.focus, "image_encoder", side_effect=AssertionError),
            ):
                data, phrases = regions.extract([row], cache)
                self.assertIsNone(phrases)
                torch.testing.assert_close(data, tuple(z[None] for z in features))
                self.assertEqual({f.suffix for f in cache.iterdir()}, {".json", ".pt"})
                (cache / "format.json").write_text("{}")
                with self.assertRaises(ValueError):
                    regions.extract([row], cache)

    def test_fit_excludes_development_and_evaluation_boxes(self):
        rows = regions.pose.read_index()
        mask = torch.tensor([r["split"] == "train" for r in rows])
        rng = torch.Generator().manual_seed(83)
        n = len(rows)
        boxes = torch.rand(n, 6, 4, generator=rng)
        boxes[:, :, :3] *= torch.tensor([640, 360, 128])
        boxes[:, :, 2] += 16
        inputs = (
            boxes,
            torch.rand(n, 6, 352, generator=rng),
            torch.randn(n, 512, generator=rng),
            torch.randn(n, 6, 512, generator=rng),
        )
        text = torch.randn(10, 3, 512, generator=rng)
        with tempfile.TemporaryDirectory() as root, patch("builtins.print"):
            a, b = Path(root) / "a", Path(root) / "b"
            with patch.object(regions, "learn", wraps=regions.learn) as spy:
                regions.training_run(rows, inputs, text, a)
            days = [r["recording"][:10] for r in rows if r["split"] == "train"]
            self.assertEqual(spy.call_count, len(set(days)) + 1)
            for d, call in zip(sorted(set(days)), spy.call_args_list[:-1], strict=True):
                torch.testing.assert_close(call.args[0][0], boxes[mask][torch.tensor([s != d for s in days])])
            original = regions.checkpoint(a)
            for x in inputs:
                x[~mask] = 42
            regions.training_run(rows, inputs, text, b)
            torch.testing.assert_close(regions.checkpoint(b), original)
            with self.assertRaises(FileExistsError):
                regions.training_run(rows, inputs, text, b)
            with patch.object(
                regions, "targets", side_effect=AssertionError("Evaluation read training targets")
            ):
                report = regions.evaluate(regions.pose.test_rows(), tuple(x[:69] for x in inputs), a)
                self.assertEqual(report["required_correct_60_percent"], 42)
                self.assertEqual(report["target_met"], report["correct"] >= 42)
                self.assertEqual(len(report["predictions"]), 69)
                with self.assertRaises(ValueError):
                    regions.evaluate(regions.pose.test_rows()[::-1], tuple(x[:69] for x in inputs), a)


if __name__ == "__main__":
    unittest.main()
