"""Offline checks for auxiliary action frames and sequences."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import meva_examples as still
import meva_motion_examples as short
import meva_regions as reg
import torch


class ExampleTests(unittest.TestCase):
    def test_interrupted_download_resumes_from_numerical_features(self):
        first, second = short.read_index()[:2]

        def fetch(row, session):
            if row == second:
                raise ConnectionError("Interrupted")
            return b"first"

        def encode(row, body):
            return torch.full((352,), 1.0 if row == first else 2.0)

        with tempfile.TemporaryDirectory() as folder, patch.object(short, "features", side_effect=encode):
            cache = Path(folder)
            with (
                patch.object(short.meva_stream, "fetch_range", side_effect=fetch),
                self.assertRaises(ConnectionError),
            ):
                short.get_motion([first, second], cache)
            self.assertFalse((cache / "motion_examples.pt").exists())
            self.assertEqual(
                [f.name for f in cache.rglob("*") if f.is_file()], [first["range_sha256"] + ".pt"]
            )
            with patch.object(short.meva_stream, "fetch_range", return_value=b"second") as fetch_again:
                result = short.get_motion([first, second], cache)
                fetch_again.assert_called_once()
                self.assertEqual(fetch_again.call_args.args[0], second)
                torch.testing.assert_close(result[:, 0], torch.tensor([1.0, 2.0]))
                torch.testing.assert_close(result, short.get_motion([first, second], cache))
                fetch_again.assert_called_once()

    def test_training_only(self):
        clips = reg.pose.read_index()
        training = {r["recording"] for r in clips if r["split"] == "train"}
        other = {r["recording"] for r in clips if r["split"] == "val"} | {
            r["recording"] for r in reg.pose.test_rows()
        }
        images = still.read_examples()
        windows = short.read_index()
        self.assertEqual(len(images), 560)
        self.assertEqual(len(windows), 556)
        self.assertEqual({sum(r["label"] == label for r in images) for label in reg.LABELS}, {56})
        for data in [images, windows]:
            ids = {r["recording"] for r in data}
            self.assertTrue(ids <= training)
            self.assertFalse(ids & other)
            self.assertEqual(len(data), len({r["range_sha256"] for r in data}))
            for r in data:
                self.assertLessEqual(r["offset"] + r["length"], r["file_size"])
                self.assertRegex(r["range_sha256"], r"^[0-9a-f]{64}$")
        for w in windows:
            f = images[w["id"]]
            self.assertEqual(f["recording"], w["recording"])
            self.assertLessEqual(w["offset"], f["offset"])
            self.assertGreaterEqual(w["offset"] + w["length"], f["offset"] + f["length"])

    def test_clip_center_features(self):
        f = torch.zeros(10, 352)
        f[:, 24:72] = 1
        f[:, 160:288] = 1
        self.assertTrue((short.center(f) == 1).all())
        self.assertTrue(torch.isfinite(short.fit_extra(f, torch.arange(10))[0][1]).all())
        torch.testing.assert_close(short.center(f), short.center(reg.reverse(reg.reverse(f))))

    def test_independent_training_days(self):
        rows = [r for r in reg.pose.read_index() if r["split"] == "train"]
        days = sorted({r["recording"][:10] for r in rows})
        n = len(rows)
        rng = torch.Generator().manual_seed(3)
        boxes = torch.rand(n, 6, 4, generator=rng)
        boxes[:, :, :3] *= torch.tensor([640, 360, 128])
        boxes[:, :, 2] += 16
        data = (
            boxes,
            torch.rand(n, 6, 352, generator=rng),
            torch.randn(n, 512, generator=rng),
            torch.randn(n, 6, 512, generator=rng),
        )
        text = torch.randn(10, 3, 512, generator=rng)
        sequences = short.read_index()
        frames = still.read_examples()
        fx = torch.randn(len(frames), 512, generator=rng)
        flow = torch.randn(len(sequences), 352, generator=rng)
        with patch.object(still, "expert", wraps=still.expert) as spy:
            a, _ = still.fit(rows, data, text, frames, fx)
            for day, call in zip(days, spy.call_args_list[:-1], strict=True):
                torch.testing.assert_close(call.args[0], fx[[r["recording"][:10] != day for r in frames]])
        with patch.object(short, "fit_extra", wraps=short.fit_extra) as spy:
            b, _ = short.fit(rows, data, text, sequences, flow)
            for day, call in zip(days, spy.call_args_list[:-1], strict=True):
                torch.testing.assert_close(
                    call.args[0], flow[[r["recording"][:10] != day for r in sequences]]
                )
        with patch.object(reg, "targets", side_effect=AssertionError("Read training locations")):
            for module, model in [(still, a), (short, b)]:
                z = module.scores(model, data)
                self.assertTrue(torch.isfinite(z).all())
                self.assertEqual(z.shape, (n, 10))
                torch.testing.assert_close(
                    z[:1], module.scores(model, tuple(v[:1] for v in data)), atol=1e-4, rtol=1e-4
                )
