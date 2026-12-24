"""Bounded, temporary object detection for the SuperAdmin preview."""

import logging
import math
import tempfile
from functools import lru_cache
from threading import Lock

import cv2
import numpy as np
from django.conf import settings
from PIL import Image, ImageOps
from rest_framework.exceptions import ParseError, UnsupportedMediaType
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsSuperAdmin

log = logging.getLogger(__name__)
# One CPU inference at a time per worker, with no waiting queue. YOLO shares predictor state.
inference_slot = Lock()
MAX_SAMPLES = 60
MAX_SIDE = 8192
MAX_PIXELS = 16_000_000
IMAGE_FORMATS = {'image/jpeg': 'JPEG', 'image/png': 'PNG', 'image/webp': 'WEBP'}
VIDEO_CODECS = {
    'video/mp4': {'avc1', 'h264', 'mp4v', 'fmp4'},
    'video/webm': {'vp80', 'vp90', 'vp8', 'vp9'},
}
BOUNDARY = (
    'COCO objects only. Conduct classification, ratings, person tracking and identity lookup are unavailable.'
)


@lru_cache(maxsize=1)
def load_detector():
    from ultralytics import YOLO

    path = settings.UPLOAD_DETECTOR_MODEL
    if not path.is_file():
        raise FileNotFoundError(path)  # Never fall back to an automatic weights download.
    return YOLO(str(path))


def check_dimensions(width, height):
    if not all(math.isfinite(n) and 0 < n <= MAX_SIDE and n == int(n) for n in (width, height)):
        raise ParseError(f'Invalid dimensions. Each side must be between 1 and {MAX_SIDE} pixels.')
    if width * height > MAX_PIXELS:
        raise ParseError(f'Media exceeds the {MAX_PIXELS:,} pixel limit.')


def predict(frame, timestamp_ms):
    result = load_detector().predict(frame, verbose=False, device='cpu')[0]
    detections = []
    for box in result.boxes if result.boxes is not None else ():
        detections.append(
            {
                'label': str(result.names[int(box.cls[0].item())]),
                'confidence': round(float(box.conf[0].item()), 4),
                'box': [round(float(value), 2) for value in box.xyxy[0].tolist()],
            }
        )
    return {'timestamp_ms': timestamp_ms, 'detections': detections}


def analyze_image(media, mime):
    try:
        # Restrict the decoder and inspect the header before loading pixel data.
        with Image.open(media, formats=[IMAGE_FORMATS[mime]]) as image:
            check_dimensions(*image.size)
            if getattr(image, 'is_animated', False):
                raise UnsupportedMediaType(mime, detail='Choose a still image.')
            rgb = ImageOps.exif_transpose(image).convert('RGB')
            frame = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR)
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError, cv2.error) as exc:
        raise ParseError('Invalid, oversized or mislabeled image.') from exc
    return {'media_type': 'image', 'width': rgb.width, 'height': rgb.height, 'frames': [predict(frame, 0)]}


def video_metadata(cap, mime):
    if not cap.isOpened():
        raise ParseError('Cannot open this video.')
    fps = cap.get(cv2.CAP_PROP_FPS)
    count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    if not (
        math.isfinite(fps)
        and 0.01 <= fps <= 240
        and math.isfinite(count)
        and 1 <= count <= 2**31 - 1
        and int(count) == count
    ):
        raise ParseError('Invalid video frame rate or frame count.')
    check_dimensions(cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    code = cap.get(cv2.CAP_PROP_FOURCC)
    if not (0 < code < 2**32 and code == int(code)):
        raise ParseError('Invalid video codec metadata.')
    codec = int(code).to_bytes(4, 'little').decode('ascii', 'replace').rstrip('\x00 ').lower()
    if codec not in VIDEO_CODECS[mime]:
        raise UnsupportedMediaType(mime, detail='Use MP4 (H.264 or MPEG-4) or WebM (VP8 or VP9).')
    return fps, int(count)


def analyze_video(media, mime):
    header = media.read(64)
    if mime == 'video/mp4':
        valid = header[4:8] == b'ftyp' and header[8:12] in (
            b'isom',
            b'iso2',
            b'iso5',
            b'iso6',
            b'mp41',
            b'mp42',
            b'avc1',
            b'M4V ',
            b'dash',
        )
    else:
        valid = header.startswith(b'\x1aE\xdf\xa3') and b'webm' in header
    if not valid:
        raise UnsupportedMediaType(mime, detail='File signature does not match the video format.')

    with tempfile.NamedTemporaryFile(suffix='.mp4' if mime == 'video/mp4' else '.webm') as video:
        for chunk in media.chunks():
            video.write(chunk)
        video.flush()
        cap = cv2.VideoCapture(video.name, cv2.CAP_FFMPEG)
        try:
            fps, count = video_metadata(cap, mime)
            samples = min(count, MAX_SAMPLES, math.ceil(count / fps))
            frames = []
            for i in range(samples):
                index = i * count // samples
                if index and not cap.set(cv2.CAP_PROP_POS_FRAMES, index):
                    raise ParseError('Video seek failed.')
                ok, frame = cap.read()
                if not ok or frame is None or not frame.size:
                    raise ParseError('Video frame could not be decoded.')
                if i == 0:
                    height, width = frame.shape[:2]
                    check_dimensions(width, height)
                elif frame.shape[:2] != (height, width):
                    raise ParseError('Video frame dimensions changed.')
                frames.append(predict(frame, round(index * 1000 / fps)))
        finally:
            cap.release()
    return {
        'media_type': 'video',
        'width': width,
        'height': height,
        'duration_ms': round(count * 1000 / fps),
        'frames': frames,
    }


class UploadDetectionTestView(APIView):
    permission_classes = (IsSuperAdmin,)
    parser_classes = (MultiPartParser,)

    def post(self, request):
        try:
            length = int(request.META.get('CONTENT_LENGTH') or 0)
        except ValueError as exc:
            raise ParseError('Invalid Content-Length.') from exc
        if length > settings.DETECTOR_REQUEST_BYTES:
            return Response({'detail': 'Multipart request exceeds 34 MiB.'}, status=413)
        media = request.FILES.get('media')
        if not media or not media.size or sum(len(files) for _, files in request.FILES.lists()) != 1:
            raise ParseError('Choose one non-empty image or video.')
        if media.size > settings.DETECTOR_FILE_BYTES:
            return Response({'detail': 'File exceeds 32 MiB.'}, status=413)
        mime = (media.content_type or '').lower()
        if mime not in IMAGE_FORMATS and mime not in VIDEO_CODECS:
            raise UnsupportedMediaType(mime, detail='Use JPEG, PNG, WebP, MP4 or WebM.')
        if not inference_slot.acquire(blocking=False):
            return Response(
                {'detail': 'Detector busy. Retry shortly.'}, status=429, headers={'Retry-After': '5'}
            )
        try:
            analyze = analyze_image if mime in IMAGE_FORMATS else analyze_video
            return Response({**analyze(media, mime), 'message': BOUNDARY})
        except (ParseError, UnsupportedMediaType):
            raise
        except cv2.error as exc:
            raise ParseError('Invalid media stream.') from exc
        except Exception:
            log.exception('Upload detector unavailable')
            return Response({'detail': 'Detector unavailable. Check model and runtime.'}, status=503)
        finally:
            inference_slot.release()
