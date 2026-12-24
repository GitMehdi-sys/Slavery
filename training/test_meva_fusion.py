"""Offline checks of video sampling, fold boundaries and evaluation."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import evaluate_meva_context as evaluation
import meva_fusion as fusion
import numpy as np
import torch


class FusionTests(unittest.TestCase):
    def test_fixed_test_sets_do_not_reuse_recordings(self):
        rows = evaluation.read_test()
        self.assertEqual(len(rows), 69)
        self.assertEqual(len({r["recording"] for r in rows}), 69)
        with tempfile.TemporaryDirectory() as tmp:
            wrong = Path(tmp) / "wrong.json"
            rows[30]["recording"] = rows[0]["recording"]
            wrong.write_text(json.dumps(rows[30:]))
            with patch.object(evaluation, "RESERVE", wrong), self.assertRaisesRegex(ValueError, "repeated"):
                evaluation.read_test()

    def test_video_input(self):
        frames = np.zeros((24, 252, 448, 3), np.uint8)
        output = fusion.video_features(frames, torch.nn.Identity())
        self.assertEqual(tuple(output.shape), (3, 16, 112, 112))
        self.assertTrue(torch.isfinite(output).all())

    def test_fold_boundaries_and_reload(self):
        rows = fusion.context.read_index()
        g = torch.Generator().manual_seed(48)
        v = torch.randn(len(rows), 512, generator=g)
        d = torch.randn(len(rows), 98, generator=g)
        x = torch.randn(len(rows), 2, 5, 512, generator=g)
        phrases = torch.randn(10, 3, 512, generator=g)
        mask = torch.tensor([r["split"] == "train" for r in rows])
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(fusion.base, "STEPS", 3),
            patch("builtins.print"),
        ):
            output = Path(tmp) / "run"
            with patch.object(fusion, "fit_heads", wraps=fusion.fit_heads) as spy:
                fusion.train(rows, v, d, x, phrases, output)
            days = [r["recording"][:10] for r in rows]
            folds = sorted({r["recording"][:10] for r in rows if r["split"] == "train"})
            self.assertEqual(spy.call_count, len(folds) + 1)
            for day, call in zip(folds, spy.call_args_list[:-1], strict=True):
                torch.testing.assert_close(call.args[0], v[mask & torch.tensor([day != a for a in days])])
            torch.testing.assert_close(spy.call_args_list[-1].args[0], v[mask])
            state = torch.load(output / "classifier.pt", weights_only=True)
            model = state["model"]
            self.assertAlmostEqual(model["weights"].sum().item(), 1)
            self.assertGreater(model["weights"][0].item(), 0)
            scores = fusion.scores(model, v[~mask], d[~mask], x[~mask])
            expected = json.loads((output / "validation.json").read_text())["predictions"]
            self.assertEqual(
                [state["run"]["labels"][i] for i in scores.argmax(1).tolist()],
                [r["predicted"] for r in expected],
            )
