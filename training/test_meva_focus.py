"""Small offline tests for the motion-focused MEVA trainer."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import meva_focus as focus
import numpy as np
import torch


class FocusTests(unittest.TestCase):
    def test_motion_focus(self):
        frames = np.zeros((24, 252, 448, 3), np.uint8)
        still = focus.crops(frames)
        self.assertEqual([x.shape[1:3] for x in still], [(96, 96), (176, 176)])
        frames[9:13, :7, -9:] = 255
        for patch_frames in focus.crops(frames):
            self.assertEqual(patch_frames[12, 0, -1, 0], 255)

    def test_temporal_direction(self):
        motion = torch.randn(3, 2, 12)
        images = torch.randn(3, 2, 5, 12)
        old = focus.descriptors(motion, images)
        rev = focus.descriptors(motion, images.flip(2))
        for i, (a, b) in enumerate(zip(old, rev, strict=True)):
            torch.testing.assert_close(a, -b if i == 2 else b)

    def test_validation_never_changes_model(self):
        rows = focus.meva_stream.read_index(focus.base.INDEX)
        g = torch.Generator().manual_seed(33)
        motion = torch.randn(len(rows), 2, 512, generator=g)
        images = torch.randn(len(rows), 2, 5, 512, generator=g)
        phrases = torch.randn(10, 3, 512, generator=g)
        val = [r["split"] == "val" for r in rows]
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"):

            def run(name):
                output = Path(tmp) / name
                score = focus.train(rows, motion, images, phrases, output)
                state = torch.load(output / "classifier.pt", weights_only=True)
                pred = focus.rank(state["model"], motion[val], images[val]).argmax(1)
                truth = torch.tensor(
                    [state["run"]["labels"].index(r["label"]) for r in rows if r["split"] == "val"]
                )
                self.assertEqual(score, focus.base.metrics(pred, truth, state["run"]["labels"]))
                return state["model"]

            original = run("a")
            motion[val] = 10000
            images[val] = -10000
            torch.testing.assert_close(original, run("b"))
            with self.assertRaises(FileExistsError):
                run("a")
            motion[0, 0, 0] = float("nan")
            with self.assertRaisesRegex(ValueError, "Non-finite"):
                run("invalid")
