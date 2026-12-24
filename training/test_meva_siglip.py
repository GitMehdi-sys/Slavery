"""Check feature and annotation separation without downloading video."""

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import meva_siglip as action
import meva_siglip_bundle as bundle
import meva_siglip_features as features
import meva_siglip_pairs as pairs
import numpy as np
import torch


class SemanticTests(unittest.TestCase):
    def test_readout_excludes_annotated_views(self):
        # Only the train split should have a final labeled crop.
        train = bundle.video.records("train")[0]
        val = bundle.video.records("val")[0]
        test = bundle.video.records("test")[0]
        boxes = torch.ones(2, 5)
        data = {r["range_sha256"]: (boxes, None) for r in (train, val, test)}
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(bundle.video, "records", side_effect=[[train], [val], [test]]),
            patch.object(torch, "load", return_value=data),
        ):
            bundle.prepare(Path(tmp), Path(tmp))
            with zipfile.ZipFile(Path(tmp) / "public.zip") as z:
                for split, n in [("train", 3), ("val", 2), ("test", 2)]:
                    row = json.loads(z.read(split + ".json"))[0]
                    self.assertEqual(len(row["boxes"]), n)
                    self.assertFalse(
                        {"label", "event_frames", "source_action"} & row.keys()
                    )

    def test_temporal_sign(self):
        x = torch.randn(4, 7, 1024)
        mean = torch.randn(1024)
        a = action.describe(x, mean)
        b = action.describe(x.flip(1), mean)
        torch.testing.assert_close(a[:, :3072], b[:, :3072])
        torch.testing.assert_close(a[:, 3072:], -b[:, 3072:])

    def test_invalid_region_is_ignored(self):
        torch.manual_seed(222)
        x = torch.randn(20, 3, 7, 1024)
        b = torch.ones(20, 3, 5)
        b[:, 2] = 0
        cost = torch.tensor([[0.2, 2.0, 10.0]]).repeat(20, 1)
        model = action.learn(
            b, x, x[:, 0], torch.arange(20) % 10, cost, torch.randn(10, 3, 1024)
        )
        z = action.proposals(model, b, x)
        self.assertEqual(z.shape, (20, len(action.NAMES), 10))
        self.assertTrue(torch.isfinite(z).all())
        x[:, 2] *= -100
        torch.testing.assert_close(z, action.proposals(model, b, x))

    def test_inverse_pairs(self):
        x = torch.randn(40, 5, 10)
        model = pairs.fit(x, torch.arange(40) % 10)
        out = pairs.predict(model, x)
        rev = pairs.predict(model, x[:, :, action.INV])
        torch.testing.assert_close(rev, out[:, action.INV])

    def test_edge_crops(self):
        x = np.zeros((7, 720, 1280, 3), np.uint8)
        z = features.patches(x, [(20, 5, 200), (1279, 719, 600)])
        self.assertEqual(z.shape, (2, 7, 256, 256, 3))
