import io
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image
from rest_framework.test import APIClient

from . import upload


class UploadTests(SimpleTestCase):
    url = '/api/v1/detections/test-upload/'

    def setUp(self):
        self.client = APIClient()
        self.user = SimpleNamespace(is_authenticated=True, is_superadmin=True)
        self.client.force_authenticate(self.user)
        mock = patch.object(upload, 'load_detector')
        self.detector = mock.start().return_value
        self.addCleanup(mock.stop)
        self.result = SimpleNamespace(names={0: 'person'}, boxes=[])
        self.detector.predict.return_value = [self.result]

    def post(self, data, mime='image/png'):
        return self.client.post(
            self.url, {'media': SimpleUploadedFile('sample', data, mime)}, format='multipart'
        )

    def png(self, width=100, height=60):
        stream = io.BytesIO()
        Image.new('RGB', (width, height)).save(stream, format='PNG')
        return stream.getvalue()

    def test_admin_only(self):
        self.user.is_superadmin = False
        self.assertEqual(self.post(self.png()).status_code, 403)
        self.client = APIClient()
        self.assertEqual(self.post(self.png()).status_code, 401)
        self.detector.predict.assert_not_called()

    def test_empty_and_spoofed_files(self):
        for data, mime, code in [
            (b'', 'image/png', 400),
            (b'fake', 'image/jpeg', 400),
            (self.png(), 'image/jpeg', 400),
            (self.png(), 'video/mp4', 415),
            (self.png(), 'image/svg+xml', 415),
        ]:
            self.assertEqual(self.post(data, mime).status_code, code)
        self.detector.predict.assert_not_called()

    def test_dimension_limit_before_decode(self):
        image = self.png(upload.MAX_SIDE + 1, 1)
        with patch('PIL.PngImagePlugin.PngImageFile.load', side_effect=AssertionError):
            self.assertEqual(self.post(image).status_code, 400)
        with patch.object(upload, 'MAX_PIXELS', 100):
            self.assertEqual(self.post(self.png()).status_code, 400)
        self.detector.predict.assert_not_called()

    def test_limits_and_backpressure(self):
        image = self.png()
        with self.settings(DETECTOR_FILE_BYTES=len(image) - 1):
            self.assertEqual(self.post(image).status_code, 413)
        with self.settings(DETECTOR_REQUEST_BYTES=len(image)):
            self.assertEqual(self.post(image).status_code, 413)
        with upload.inference_slot:
            self.assertEqual(self.post(image).status_code, 429)
        self.detector.predict.assert_not_called()

    def test_coordinates_and_empty_predictions(self):
        data = self.post(self.png()).json()
        self.assertEqual((data['width'], data['height']), (100, 60))
        self.assertEqual(data['frames'], [{'timestamp_ms': 0, 'detections': []}])
        self.result.boxes = [
            SimpleNamespace(xyxy=np.array([[1, 2, 95, 55]]), cls=np.array([0]), conf=np.array([0.85]))
        ]
        detections = self.post(self.png()).json()['frames'][0]['detections']
        self.assertEqual(detections, [{'box': [1, 2, 95, 55], 'label': 'person', 'confidence': 0.85}])

    def test_video_validation_and_sampling(self):
        cap = Mock()
        props = {
            cv2.CAP_PROP_FPS: 10,
            cv2.CAP_PROP_FRAME_COUNT: 20,
            cv2.CAP_PROP_FRAME_WIDTH: 30,
            cv2.CAP_PROP_FRAME_HEIGHT: 60,
            cv2.CAP_PROP_FOURCC: int.from_bytes(b'avc1', 'little'),
        }
        cap.get.side_effect = props.get
        cap.read.return_value = (False, None)
        with patch.object(cv2, 'VideoCapture', return_value=cap):

            def video():
                return self.post(b'\0\0\0\x18ftypisom', 'video/mp4')

            for prop, value, code in [
                (cv2.CAP_PROP_FPS, float('nan'), 400),
                (cv2.CAP_PROP_FPS, 0, 400),
                (cv2.CAP_PROP_FRAME_WIDTH, -1, 400),
                (cv2.CAP_PROP_FRAME_COUNT, float('inf'), 400),
                (cv2.CAP_PROP_FOURCC, int.from_bytes(b'fake', 'little'), 415),
            ]:
                with patch.dict(props, {prop: value}):
                    self.assertEqual(video().status_code, code)
            self.assertEqual(video().status_code, 400)
            self.detector.predict.assert_not_called()
            cap.release.assert_called()
            cap.read.return_value = (True, np.zeros((60, 30, 3)))
            self.assertEqual([f['timestamp_ms'] for f in video().json()['frames']], [0, 1000])
