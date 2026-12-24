"""No remote media or detector downloads needed."""

import json
import tempfile
import unittest
from pathlib import Path

import torch
from handling_model import aggregate, checked_data, evaluate, fit, scores, train
from handling_review import polygon, review
from handling_split import ROOT
from handling_tracks import TIMES

ZONE = [[0.2, 0.2], [0.8, 0.2], [0.8, 0.9], [0.2, 0.9]]
DOWN = torch.tensor([0.0, 0.0, 0.0, 1.0])
ITEM = [50, 60, 60, 70, 0.8, 39]


def observation():
    frames = []
    for i in range(len(TIMES)):
        joints = [[50, 40, 0.8] for _ in range(12)]
        if i == 9:
            joints[4] = [53, 61, 0.9]
        frames.append([[[7, [30, 10, 68, 92], 0.9, joints]], [ITEM] if i >= 9 else []])
    return {"shape": [100, 100], "frames": frames}


class HandlingTest(unittest.TestCase):
    def test_manifest(self):
        plan = json.loads((ROOT / "handling_windows.json").read_text())
        observations = [
            {"source": {k: r[k] for k in ("recording", "center", "range_sha256")}}
            for r in plan
        ]
        self.assertEqual(len(plan), 344)
        self.assertEqual(len(checked_data(plan, observations)), 64)
        with self.assertRaisesRegex(ValueError, "overlapping"):
            checked_data(plan + plan[:1], observations + observations[:1])
        with self.assertRaisesRegex(ValueError, "Split"):
            checked_data([{**plan[0], "split": "test"}], observations[:1])
        with self.assertRaisesRegex(ValueError, "changed"):
            checked_data([{**plan[0], "range_sha256": "changed"}], observations[:1])
        observations[0]["source"]["label"] = "carry"
        with self.assertRaisesRegex(ValueError, "Metadata"):
            checked_data(plan, observations)

    def test_scores(self):
        x = torch.tensor(aggregate(observation()), dtype=torch.float)
        empty = aggregate({"frames": [([], []) for _ in TIMES]})
        self.assertEqual(x.shape, empty.shape)
        heads = fit(torch.eye(4), torch.arange(4), 0.1)
        self.assertEqual(scores(heads, torch.eye(4)).argmax(1).tolist(), [0, 1, 2, 3])
        self.assertEqual(scores(heads, torch.eye(4)[0]).shape, (4,))

    def test_checkpoint(self):
        seen = set()
        plan = []
        obs = []
        for r in json.loads((ROOT / "handling_windows.json").read_text()):
            key = (r["split"], r["label"])
            if key in seen:
                continue
            seen.add(key)
            plan.append(r)
            obs.append(
                {
                    **observation(),
                    "source": {
                        k: r[k] for k in ("recording", "center", "range_sha256")
                    },
                }
            )
        with tempfile.TemporaryDirectory() as root:
            out = Path(root) / "model"
            train(plan, obs, out)
            with self.assertRaises(FileExistsError):
                train(plan, obs, out)
            self.assertEqual(evaluate(plan, obs, out)["test"]["n"], 4)
            with self.assertRaisesRegex(ValueError, "Manifest"):
                evaluate(list(reversed(plan)), list(reversed(obs)), out)
            (out / "handling.pt").write_bytes(b"broken")
            with self.assertRaisesRegex(ValueError, "Checkpoint"):
                evaluate(plan, obs, out)

    def test_possible_put_down(self):
        result = review(observation(), DOWN, ZONE)
        self.assertEqual(result["decision"], "human_review_only")
        self.assertEqual(result["evidence"]["contact_seconds"], 3.0)
        self.assertEqual(result["evidence"]["track_id"], 7)
        self.assertEqual(len(result["evidence"]["object_boxes"]), 4)

    def test_missing_context(self):
        obs = observation()
        self.assertEqual(review(obs, DOWN, None)["reason"], "missing_zone")
        with self.assertRaises(ValueError):
            polygon([[0, 0], [0, 0], [2, 3]])
        self.assertEqual(
            review(obs, DOWN, [[0, 0], [0.1, 0], [0, 0.1]])["decision"], "abstain"
        )
        self.assertEqual(review(obs, DOWN * 0.05, ZONE)["reason"], "small_score_margin")
        self.assertEqual(
            review(obs, DOWN * float("nan"), ZONE)["reason"], "invalid_scores"
        )
        self.assertEqual(
            review({"frames": [([], []) for _ in TIMES]}, DOWN, ZONE)["reason"],
            "missing_track",
        )

    def test_no_object_or_ambiguous_contact(self):
        for cause in ["already_present", "gone", "no_hand", "ambiguous", "still_held"]:
            with self.subTest(cause=cause):
                obs = observation()
                frames = obs["frames"]
                if cause == "already_present":
                    frames[2][1].append(ITEM)
                if cause == "gone":
                    frames[11][1].clear()
                if cause == "no_hand":
                    frames[9][0][0][3][4][2] = 0.0
                if cause == "ambiguous":
                    for people, _ in frames:
                        people.append([8, *people[0][1:]])
                if cause == "still_held":
                    frames[12][0][0][3][4] = [52, 60, 0.8]
                self.assertEqual(review(obs, DOWN, ZONE)["decision"], "abstain")


if __name__ == "__main__":
    unittest.main()
