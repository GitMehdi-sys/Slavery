"""Offline tests for the MEVA streaming pilot."""

import hashlib
import struct
import unittest
from unittest.mock import MagicMock, patch

import meva_stream as meva


class StreamTests(unittest.TestCase):
    def test_pilot_splits(self):
        rows = meva.read_index()
        for split, count in [('train', 5), ('val', 3)]:
            subset = [r for r in rows if r['split'] == split]
            self.assertEqual(len(subset), count)
            self.assertEqual(
                {r['label'] for r in subset}, {'object_transfer', 'set_down_object', 'pick_up_object'}
            )
        for row in rows:
            for start, end in row['event_frames']:
                self.assertLessEqual(row['first_frame'], start)
                self.assertLessEqual(end, row['first_frame'] + meva.WINDOW)
        with (
            patch.object(meva.json, 'loads', return_value=rows + [dict(rows[0], split='val')]),
            self.assertRaisesRegex(ValueError, 'disjoint'),
        ):
            meva.read_index()

    def setUp(self):
        self.row = dict(
            meva.read_index()[0],
            offset=20,
            length=3,
            file_size=100,
            range_sha256=hashlib.sha256(b'abc').hexdigest(),
        )
        response = MagicMock(
            status_code=206, headers={'Content-Range': 'bytes 20-22/100', 'Content-Length': '3'}
        )
        response.__enter__.return_value = response
        response.iter_content.return_value = [b'a', b'bc']
        self.response = response

    def test_range_request(self):
        with patch.object(meva.requests, 'get', return_value=self.response) as get:
            self.assertEqual(meva.fetch_range(self.row), b'abc')
            options = get.call_args.kwargs
            self.assertTrue(options['stream'])
            self.assertFalse(options['allow_redirects'])
            self.assertEqual(options['headers']['Range'], 'bytes=20-22')
            self.assertEqual(options['headers']['If-Match'], f'"{self.row["etag"]}"')

    def test_reject_full_file_or_wrong_range_before_read(self):
        with patch.object(meva.requests, 'get', return_value=self.response) as get:
            with self.assertRaises(ValueError):
                meva.fetch_range(dict(self.row, length=20_000_000, file_size=30_000_000))
            get.assert_not_called()
            for code, value in [(200, 'bytes 20-22/100'), (206, 'bytes 21-23/100')]:
                self.response.status_code = code
                self.response.headers['Content-Range'] = value
                with self.assertRaises(ValueError):
                    meva.fetch_range(self.row)
            self.response.iter_content.assert_not_called()

    def test_retry_only_transport_failure(self):
        with (
            patch.object(meva.requests, 'get', side_effect=[meva.requests.Timeout(), self.response]) as get,
            patch.object(meva.time, 'sleep'),
        ):
            self.assertEqual(meva.fetch_range(self.row), b'abc')
            self.assertEqual(get.call_count, 2)
            self.assertEqual(get.call_args_list[0], get.call_args_list[1])

    def test_detect_corrupt_or_partial_range(self):
        with patch.object(meva.requests, 'get', return_value=self.response):
            for data in [b'bad', b'ab', b'abcd']:
                self.response.iter_content.return_value = [data]
                with self.assertRaises(ValueError):
                    meva.fetch_range(self.row)

    def test_avi_padding_and_truncation(self):
        body = struct.pack('<4sI', b'00dc', 3) + b'abc\x00'
        self.assertEqual(meva.unpack_h264(body * 2), b'abcabc')
        for broken in [body[:5], body[:-1], b'junk' + body[4:]]:
            with self.assertRaises(ValueError):
                meva.unpack_h264(broken)
