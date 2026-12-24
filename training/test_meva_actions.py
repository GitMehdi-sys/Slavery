"""Offline checks for the multi-action classifier, with no video or model downloads."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import meva_actions as actions
import meva_stream
import numpy as np
import torch


class ActionTests(unittest.TestCase):
    def test_index_coverage(self):
        rows = meva_stream.read_index(actions.INDEX)
        splits, labels = actions.split_rows(rows)
        self.assertEqual(len(labels), 10)
        self.assertEqual(len(splits['train']), 43)
        self.assertEqual(len(splits['val']), 20)
        for label in labels:
            self.assertGreaterEqual(sum(r['label'] == label for r in splits['train']), 3)
            self.assertEqual(sum(r['label'] == label for r in splits['val']), 2)
        for row in rows:
            self.assertRegex(row['range_sha256'], r'^[0-9a-f]{64}$')
            self.assertRegex(row['annotation_sha256'], r'^[0-9a-f]{64}$')
            self.assertLessEqual(row['length'], 16_000_000)
            self.assertLessEqual(row['offset'] + row['length'], row['file_size'])

    def test_index_rejects_overlap_omitted_class_and_duplicate_content(self):
        rows = meva_stream.read_index(actions.INDEX)
        with self.assertRaisesRegex(ValueError, 'Overlapping'):
            actions.split_rows(rows + [dict(rows[0], first_frame=rows[0]['first_frame'] + 1)])
        with self.assertRaisesRegex(ValueError, 'validation examples'):
            actions.split_rows([r for r in rows if r['label'] != rows[0]['label'] or r['split'] == 'train'])
        rows[0]['range_sha256'] = rows[-1]['range_sha256']
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            actions.split_rows(rows)

    def test_classifier_uses_training_rows_only(self):
        rows = meva_stream.read_index(actions.INDEX)
        _, labels = actions.split_rows(rows)
        features = torch.eye(len(labels))[[labels.index(row['label']) for row in rows]]
        with tempfile.TemporaryDirectory() as tmp, patch('builtins.print'):
            output = Path(tmp)
            with patch.object(actions, 'backbone'), patch.object(actions, 'extract', return_value=features):
                actions.train(output)
            report = json.loads((output / 'validation.json').read_text())
            self.assertAlmostEqual(report['validation']['accuracy'], 1.0)
            checkpoint = output / 'classifier.pt'
            first = torch.load(checkpoint, weights_only=True)['head']
            with self.assertRaises(FileExistsError):
                actions.train(output)
            features[[r['split'] == 'val' for r in rows]] = 1000.0
            second_dir = output / 'second'
            with patch.object(actions, 'backbone'), patch.object(actions, 'extract', return_value=features):
                actions.train(second_dir)
            second = torch.load(second_dir / 'classifier.pt', weights_only=True)['head']
            for key in first:
                torch.testing.assert_close(first[key], second[key])
            with self.assertRaisesRegex(ValueError, 'Invalid validation'):
                actions.predict(output, None, 0, -1)

    def test_feature_shapes_and_normalization(self):
        frames = np.zeros((16, 112, 112, 3), dtype=np.uint8)
        fake_encoder = torch.nn.Sequential(torch.nn.AdaptiveAvgPool3d(1), torch.nn.Flatten())
        with patch.object(meva_stream, 'read_frames', return_value=frames), patch('builtins.print'):
            output = actions.extract(fake_encoder, [{'label': 'test', 'split': 'train'}], None)
        self.assertEqual(tuple(output.shape), (1, 3))
        self.assertTrue(torch.isfinite(output).all())

    def test_confusion_orientation(self):
        result = actions.metrics(torch.tensor([0, 0, 1]), torch.tensor([0, 1, 1]), ['a', 'b'])
        self.assertEqual(result['confusion_matrix'], [[1, 0], [1, 1]])
        self.assertEqual(result['correct_by_label'], {'a': 1, 'b': 1})
        self.assertAlmostEqual(result['macro_f1'], 2 / 3)
