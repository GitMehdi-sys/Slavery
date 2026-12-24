"""Offline coverage for the wider-view action classifier."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import meva_context as context
import numpy as np
import torch


class ContextTests(unittest.TestCase):
    def test_original_validation_is_unchanged(self):
        rows = context.read_index()
        splits, labels = context.base.split_rows(rows)
        original = context.meva_stream.read_index(context.base.INDEX)
        self.assertEqual(splits["val"], [r for r in original if r["split"] == "val"])
        self.assertEqual(len(splits["train"]), 135)
        self.assertEqual(labels, sorted(context.focus.PROMPTS))
        self.assertTrue(
            {r["recording"][:10] for r in splits["train"]}.isdisjoint(
                r["recording"][:10] for r in splits["val"]
            )
        )
        self.assertTrue(all(r["source_action"].startswith("person_") for r in rows[len(original) :]))

    def test_still_and_moving_windows(self):
        frames = np.zeros((24, 252, 448, 3), np.uint8)
        self.assertEqual(int(context.dynamics(frames).count_nonzero()), 0)
        for i, frame in enumerate(frames):
            frame[10 + i : 30 + i, 150:170] = 255
        flow = context.dynamics(frames)
        self.assertEqual(tuple(flow.shape), (98,))
        self.assertTrue(torch.isfinite(flow).all())
        self.assertGreater(int(flow.count_nonzero()), 0)

    def test_held_out_clips_do_not_affect_fitted_weights(self):
        rows = context.read_index()
        g = torch.Generator().manual_seed(23)
        d = torch.randn(len(rows), 98, generator=g)
        x = torch.randn(len(rows), 2, 5, 512, generator=g)
        phrases = torch.randn(10, 3, 512, generator=g)
        val = [r["split"] == "val" for r in rows]
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"):

            def run(name):
                path = Path(tmp) / name
                metrics = context.train(rows, d, x, phrases, path)
                state = torch.load(path / "classifier.pt", weights_only=True)
                pred = context.rank(state["model"], d[val], x[val]).argmax(1)
                labels = state["run"]["labels"]
                truth = torch.tensor([labels.index(r["label"]) for r in rows if r["split"] == "val"])
                self.assertEqual(metrics, context.base.metrics(pred, truth, labels))
                return state["model"]

            first = run("run1")
            d[val] = -10000
            x[val] = 10000
            torch.testing.assert_close(first, run("run2"))
            with self.assertRaises(FileExistsError):
                run("run1")
