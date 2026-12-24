"""Offline tests for the ten-action pose model. They do not fetch video or weights."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import meva_pose as pose
import numpy as np
import torch


class PoseTests(unittest.TestCase):
    def test_additions_only_in_train(self):
        fixed = pose.context.read_index()
        train = pose.read_index()
        test = pose.test_rows()
        self.assertEqual(train[: len(fixed)], fixed)
        self.assertEqual(len(train) - len(fixed), 79)
        self.assertEqual(sum(r["split"] == "train" for r in train), 214)
        self.assertEqual(len(test), 69)
        self.assertEqual(
            len({r["recording"] for r in test + train}) - len({r["recording"] for r in train}), 69
        )
        classes = {r["source_action"]: r["label"] for r in fixed}
        for r in train[len(fixed) :]:
            self.assertEqual(classes[r["source_action"]], r["label"])
            self.assertEqual(r["split"], "train")
            self.assertRegex(r["range_sha256"], r"^[0-9a-f]{64}$")
            self.assertLessEqual(r["offset"] + r["length"], r["file_size"])

    def test_missing_people_and_duplicate_zoom(self):
        empty = np.empty((0, 57))
        frames = np.zeros((10, 360, 640, 3), np.uint8)
        people = [empty] * 10
        objects = [np.empty((0, 6))] * 3
        self.assertTrue(pose.use_zoom(people))
        d = pose.geometry(frames, people, objects)
        self.assertTrue(torch.isfinite(d).all())
        self.assertEqual(d.numel(), 199)
        box = np.zeros((1, 57), np.float32)
        box[0, :5] = [5, 10, 30, 90, 0.74]
        groups = pose.combine([box] * 10, [box] * 6)
        self.assertFalse(pose.use_zoom(groups))
        self.assertTrue(all(len(group) == 1 for group in groups))
        self.assertEqual(len(pose.tracks(groups)), 1)
        self.assertEqual(len(pose.views(frames, {})), 4)
        self.assertTrue(torch.isfinite(pose.geometry(frames, groups, objects)).all())

    def test_train_day_folds_and_no_validation_leakage(self):
        rows = pose.read_index()
        g = torch.Generator().manual_seed(25)
        d = torch.randn(len(rows), 199, generator=g)
        x = torch.randn(len(rows), 4, 512, generator=g)
        text = torch.randn(10, 3, 512, generator=g)
        mask = torch.tensor([r["split"] == "train" for r in rows])
        dates = [row["recording"][:10] for row in rows]
        days = sorted({r["recording"][:10] for r in rows if r["split"] == "train"})
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"):

            def run(path):
                metrics = pose.training_run(rows, d, x, text, path)
                model = pose.checkpoint(path)["model"]
                pred = pose.scores(model, d[~mask], x[~mask]).argmax(1)
                y = torch.tensor([model["labels"].index(r["label"]) for r in rows if r["split"] == "val"])
                self.assertEqual(pose.base.metrics(pred, y, model["labels"]), metrics)
                return model

            with patch.object(pose, "learn", wraps=pose.learn) as spy:
                original = run(Path(tmp) / "a")
            self.assertEqual(len(spy.call_args_list), len(days) + 1)
            for day, call in zip(days, spy.call_args_list[:-1], strict=True):
                torch.testing.assert_close(call.args[0], d[mask & torch.tensor([a != day for a in dates])])
            torch.testing.assert_close(spy.call_args_list[-1].args[0], d[mask])
            d[~mask] = 10000
            x[~mask] = -10000
            changed = run(Path(tmp) / "b")
            self.assertEqual(original.pop("labels"), changed.pop("labels"))
            torch.testing.assert_close(original, changed)
            with self.assertRaises(FileExistsError):
                run(Path(tmp) / "a")
