"""Offline checks with generated media only. Run unittest discover -s training."""

import csv
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import fetch_mivia_iwdd as fetch
import import_mivia_annotations as importer
import numpy as np
import prepare_dataset
from evaluate_events import evaluation_threshold, first_alarm, summarize, windows
from import_mivia_annotations import audit_folder, parse_annotation, stratify
from media_audit import read_manifest, safe_path


class DatasetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / 'TRAINING_SET'
        self.labels = self.folder / 'labels'
        self.videos = self.folder / 'videos'
        self.labels.mkdir(parents=True)
        self.videos.mkdir()
        self.positive = {
            'label': 'true',
            'timestamp': 0.5,
            'metadata': {
                'video_id': 'a.mp4',
                'duration': 5,
                'event_type': 'static dumping',
                'time_of_day': 'day',
                'lighting': 'high',
            },
        }
        self.negative = {
            'label': 'false',
            'timestamp': -1,
            'metadata': {'video_id': 'b.mp4', 'duration': 5, 'event_type': 'normal'},
        }

    def make_pair(self, data, color):
        video = self.videos / data['metadata']['video_id']
        (self.labels / video.with_suffix('.json').name).write_text(json.dumps(data))
        writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*'mp4v'), 8, (48, 32))
        self.assertTrue(writer.isOpened())
        for _ in range(40):
            writer.write(np.full((32, 48, 3), color, np.uint8))
        writer.release()
        return video

    def audit(self, count):
        errors = []
        rows = audit_folder(self.root, self.folder, 'train', 'generated', count, errors)
        return rows, errors

    def test_annotation_times_and_labels(self):
        self.assertEqual(parse_annotation(self.positive, 5), ('static_dumping', 0.5))
        self.assertEqual(parse_annotation(self.negative, 5), ('no_dumping', None))
        for value in (-1, 5, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                parse_annotation(dict(self.positive, timestamp=value), 5)
        with self.assertRaises(ValueError):
            parse_annotation(self.positive, 2)
        with self.assertRaises(ValueError):
            parse_annotation(dict(self.negative, label='unknown'), 5)

    def test_matched_context(self):
        self.make_pair(self.positive, 25)
        self.make_pair(self.negative, 100)
        rows, errors = self.audit(2)
        self.assertFalse(errors)
        self.assertEqual([float(r['end_seconds']) - float(r['start_seconds']) for r in rows], [4, 4])
        self.assertEqual(rows[0]['onset_seconds'], 0.5)
        self.assertEqual(rows[0]['lighting'], 'high')

    def test_audit_reports_all_missing_duplicate_corrupt_and_unsafe_pairs(self):
        video = self.make_pair(self.positive, 50)
        video.write_bytes(b'invalid')
        (self.labels / 'dup.json').write_text(json.dumps(self.positive))
        (self.labels / 'b.json').write_text(json.dumps(self.negative))
        self.negative['metadata']['video_id'] = '../outside.mp4'
        (self.labels / 'escape.json').write_text(json.dumps(self.negative))
        (self.videos / 'extra.mp4').touch()
        _, errors = self.audit(4)
        reasons = {e.get('reason') for e in errors}
        self.assertTrue(
            {
                'invalid_video_id',
                'video_unreadable',
                'duplicate_annotation',
                'annotation_missing',
                'video_missing',
            }
            <= reasons
        )

    def test_traversal_and_symlinks(self):
        (self.root / 'link').symlink_to(self.root.parent)
        for name in ('/tmp/file.mp4', '../file.mp4', 'dir/../file.mp4', 'link/file.mp4', 'C:\\file.mp4'):
            with self.assertRaises(ValueError):
                safe_path(self.root, name)

    def test_cleaner_rejects_session_and_content_leakage(self):
        self.make_pair(self.positive, 30)
        self.make_pair(self.negative, 90)
        rows, _ = self.audit(2)
        annotations = self.root / 'annotations.csv'
        manifest = self.root / 'manifest.csv'
        rejected = self.root / 'reject.csv'
        for reason, second in [
            ('session_split_leakage', dict(rows[1], session_id=rows[0]['session_id'])),
            ('duplicate_video_split_leakage', dict(rows[0], session_id='other')),
        ]:
            with annotations.open('w') as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows([rows[0], dict(second, split='val')])
            with (
                patch(
                    'sys.argv',
                    [
                        'clean',
                        '--data-root',
                        str(self.root),
                        '--annotations',
                        str(annotations),
                        '--output',
                        str(manifest),
                        '--rejected',
                        str(rejected),
                    ],
                ),
                self.assertRaises(SystemExit),
            ):
                prepare_dataset.main()
            self.assertEqual(rejected.read_text().count(reason), 2)
            with self.assertRaises(ValueError):
                read_manifest(manifest, self.root, {'train'})

    def test_held_out_threshold_requires_matching_validation_run(self):
        report = self.root / 'val.json'
        report.write_text(
            json.dumps(
                {
                    'split': 'val',
                    'threshold': 0.7,
                    'stride_seconds': 1,
                    'window_seconds': 4,
                    'manifest_sha256': 'data',
                    'checkpoint_sha256': 'model',
                }
            )
        )
        self.assertEqual(evaluation_threshold('test', None, report, 'data', 'model'), 0.7)
        for threshold, model in [(None, 'other'), (0.3, 'model')]:
            with self.assertRaises(ValueError):
                evaluation_threshold('test', threshold, report, 'data', model)

    def test_repeatable_stratification(self):
        rows = [{'label': i % 2, 'split': 'train'} for i in range(10)]
        copy = [dict(r) for r in rows]
        stratify(rows, 17, 0.2)
        stratify(copy, 17, 0.2)
        self.assertEqual(rows, copy)
        self.assertEqual([r['label'] for r in rows if r['split'] == 'val'].count(0), 1)

    def test_official_public_set_is_only_used_as_test(self):
        # Additional directories should never change which split gets evaluated.
        (self.root / 'unrelated').mkdir()
        with (
            patch(
                'sys.argv',
                [
                    'import',
                    '--data-root',
                    str(self.root),
                    '--permission-ref',
                    'generated',
                    '--include-public-test',
                ],
            ),
            patch.object(
                importer,
                'audit_folder',
                side_effect=[
                    [{'label': 'no_dumping', 'split': 'train'}],
                    [{'label': 'no_dumping', 'split': 'test'}],
                ],
            ) as audit,
            patch.object(importer, 'stratify') as split,
        ):
            importer.main()
        self.assertEqual(audit.call_args_list[0].args[1:3], (self.folder, 'train'))
        self.assertEqual(audit.call_args_list[1].args[1:3], (self.root / 'VALIDATION_SET', 'test'))
        split.assert_called_once()
        with (self.root / 'annotations.csv').open() as stream:
            self.assertEqual([r['split'] for r in csv.DictReader(stream)], ['train', 'test'])

    def test_drive_metadata_rejects_changed_ids_and_truncated_transfers(self):
        path = self.labels / 'a.json'
        entry = SimpleNamespace(id='expected')
        key = path.relative_to(self.root).as_posix()
        data = json.dumps(self.positive).encode()
        index = {'source': {key: ['changed', len(data)]}}
        with self.assertRaises(ValueError):
            fetch.check_index('source', {path: entry}, self.root, index)
        index['source'][key] = ['expected', len(data) + 1]
        sizes = fetch.check_index('source', {path: entry}, self.root, index)

        def truncated(output, **kwargs):
            Path(output).write_bytes(data)
            return output

        with (
            patch.object(fetch.gdown, 'download', side_effect=truncated),
            self.assertRaisesRegex(ValueError, 'size_mismatch'),
        ):
            fetch.download(entry, path, None, {}, sizes[path])
        self.assertFalse(path.exists())

    def test_fetch_does_not_trust_existing_or_partial_files(self):
        video = self.make_pair(self.positive, 30)
        label = self.labels / 'a.json'
        files = {p.name: p.read_bytes() for p in (video, label)}
        entries = [SimpleNamespace(id=p.name, local_path=str(p)) for p in (video, label)]

        def fake_download(id, output, progress, **kwargs):
            content = files[id]
            Path(output).write_bytes(content)
            progress(len(content), len(content))
            return output

        def run():
            fetch.fetch_folder('test', self.root, 1, 1, 'generated')

        with (
            patch.object(fetch.gdown, 'download_folder', return_value=entries) as listing,
            patch.object(fetch.gdown, 'download', side_effect=fake_download) as transfer,
        ):
            run()
            run()
            self.assertEqual(transfer.call_count, 2)
            video.write_bytes(b'partial')
            run()
            self.assertEqual(transfer.call_count, 3)
            self.assertEqual(video.read_bytes(), files[video.name])
            label.write_bytes(b'X' * label.stat().st_size)
            transfer.side_effect = TimeoutError('interrupted')
            with self.assertRaises(SystemExit):
                run()
            self.assertFalse(json.loads((self.root / '.test.json').read_text())['complete'])
            transfer.side_effect = fake_download
            run()
            self.assertEqual(label.read_bytes(), files[label.name])
            listing.return_value = entries[:1]
            with self.assertRaises(SystemExit):
                run()


class EventTests(unittest.TestCase):
    def test_first_alarm_is_causal(self):
        self.assertEqual(list(windows(5.5)), [(0, 4), (1, 5), (1.5, 5.5)])
        self.assertEqual(list(windows(2)), [(0, 2)])
        self.assertEqual(first_alarm('sample', 6, lambda _, start, end: start / 2, 0.5), (5, 0.5))
        self.assertEqual(first_alarm('sample', 6, lambda *_: 0, 0.5), (None, None))

    def test_tolerance_endpoints_early_late_missing_and_negative(self):
        pairs = [(5, 2), (5, 15), (5, 1.99), (5, 15.01), (5, None), (None, 6), (None, None)]
        report = summarize(
            [
                {
                    'onset': g,
                    'alarm': p,
                    'label': 'static_dumping' if g else 'no_dumping',
                    'time_of_day': 'day' if g else 'night',
                    'lighting': 'high',
                }
                for g, p in pairs
            ]
        )
        data = report['overall']
        self.assertEqual((data['tp'], data['fp'], data['fn'], data['tn']), (2, 3, 1, 1))
        self.assertEqual(data['mistimed'], 2)
        self.assertAlmostEqual(data['precision'], 2 / 5)
        self.assertAlmostEqual(data['recall'], 2 / 3)
        self.assertAlmostEqual(data['f1'], 0.5)
        self.assertEqual(report['by_condition']['time_of_day']['night']['negative_false_alarms'], 1)
