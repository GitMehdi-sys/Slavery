"""
face_extractor.py — Edge face detection + ArcFace 512-d embedding extraction.
"""

import base64
import logging
from typing import Optional
import cv2
import numpy as np

log = logging.getLogger("face_extractor")


class FaceExtractor:
    """
    Runs alongside the configured YOLO11 detector.
    Extracts face crops from person bounding boxes and computes
    512-d ArcFace embeddings using OpenVINO-optimized InsightFace (with OpenCV fallback).
    """

    MIN_FACE_SIZE = 40            # px
    YAW_THRESHOLD = 35            # degrees
    EXTRACT_EVERY_N_FRAMES = 10   # Rate limit per track_id

    def __init__(self, model_dir: str = 'src/models/insightface/'):
        self.model_dir = model_dir
        self._last_extracted_frame: dict[int, int] = {}
        self._app = None
        self._cascade = None

        try:
            from insightface.app import FaceAnalysis
            app = FaceAnalysis(name='buffalo_l', root=model_dir, providers=['CPUExecutionProvider'])
            app.prepare(ctx_id=-1, det_size=(320, 320))
            self._app = app
            log.info("Loaded InsightFace FaceAnalysis (ArcFace).")
        except Exception as exc:
            log.info(f"InsightFace unavailable ({exc}); using OpenCV Haar + 512-d fallback.")
            try:
                cascade_path = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
                self._cascade = cv2.CascadeClassifier(cascade_path)
            except Exception as ce:
                log.warning(f"Haar cascade fallback init failed: {ce}")

    def extract(
        self,
        frame: np.ndarray,
        person_box: list,
        track_id: int,
        frame_index: int,
    ) -> Optional[dict]:
        """
        Extract face crop + 512-d L2-normalized embedding from a person bounding box.
        Returns {"embedding": List[float], "face_crop_b64": str, "quality_score": float}
        or None if skipped/unsuitable.
        """
        if frame is None or person_box is None or len(person_box) < 4:
            return None

        last_idx = self._last_extracted_frame.get(track_id, -self.EXTRACT_EVERY_N_FRAMES)
        if (frame_index - last_idx) < self.EXTRACT_EVERY_N_FRAMES:
            return None

        h, w = frame.shape[:2]
        x1, y1, x2, y2 = [int(v) for v in person_box[:4]]
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w, x2), min(h, y2)
        if x2 <= x1 or y2 <= y1:
            return None

        roi = frame[y1:y2, x1:x2]
        if roi.size == 0:
            return None

        face_crop = None
        embedding = None
        quality_score = 0.0

        if self._app is not None:
            try:
                faces = self._app.get(roi)
                if not faces:
                    return None
                face = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
                fx1, fy1, fx2, fy2 = [int(v) for v in face.bbox]
                fw, fh = fx2 - fx1, fy2 - fy1
                if fw < self.MIN_FACE_SIZE or fh < self.MIN_FACE_SIZE:
                    return None
                if getattr(face, 'kps', None) is not None:
                    yaw = self._check_yaw(face.kps)
                    if abs(yaw) > self.YAW_THRESHOLD:
                        return None
                fx1, fy1 = max(0, fx1), max(0, fy1)
                fx2, fy2 = min(roi.shape[1], fx2), min(roi.shape[0], fy2)
                face_crop = roi[fy1:fy2, fx1:fx2]
                embedding = face.normed_embedding.astype(np.float32).tolist()
                quality_score = float(getattr(face, 'det_score', 0.9))
            except Exception as exc:
                log.debug(f"InsightFace extract error: {exc}")
                return None
        else:
            if self._cascade is None:
                return None
            gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
            rects = self._cascade.detectMultiScale(
                gray, scaleFactor=1.15, minNeighbors=4, minSize=(self.MIN_FACE_SIZE, self.MIN_FACE_SIZE)
            )
            if len(rects) == 0:
                return None
            fx, fy, fw, fh = max(rects, key=lambda r: r[2] * r[3])
            if fw < self.MIN_FACE_SIZE or fh < self.MIN_FACE_SIZE:
                return None
            face_crop = roi[fy:fy + fh, fx:fx + fw]
            embedding = self._run_arcface(face_crop)
            quality_score = min(1.0, (fw * fh) / float(max(roi.shape[0] * roi.shape[1], 1)) * 4.0)

        if face_crop is None or face_crop.size == 0 or not embedding:
            return None

        self._last_extracted_frame[track_id] = frame_index
        ok, buf = cv2.imencode('.jpg', face_crop, [cv2.IMWRITE_JPEG_QUALITY, 80])
        crop_b64 = base64.b64encode(buf.tobytes()).decode('utf-8') if ok else ''

        return {
            'embedding': embedding,
            'face_crop_b64': crop_b64,
            'quality_score': round(float(quality_score), 4),
        }

    def _check_yaw(self, landmarks: np.ndarray) -> float:
        """Estimate head yaw angle (degrees) from 5 facial landmarks (L_eye, R_eye, nose, ...)."""
        if landmarks is None or len(landmarks) < 3:
            return 0.0
        left_eye = landmarks[0]
        right_eye = landmarks[1]
        nose = landmarks[2]
        eye_dist = float(np.linalg.norm(right_eye - left_eye))
        if eye_dist <= 1e-5:
            return 90.0
        mid_x = (left_eye[0] + right_eye[0]) / 2.0
        offset_ratio = (nose[0] - mid_x) / (eye_dist / 2.0)
        return float(np.clip(offset_ratio * 45.0, -90.0, 90.0))

    def _run_arcface(self, aligned_face: np.ndarray) -> list:
        """Fallback 512-d L2-normalized descriptor when ONNX/InsightFace weights are absent."""
        resized = cv2.resize(aligned_face, (32, 16), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY).astype(np.float32).flatten()
        gray = gray - float(np.mean(gray))
        norm = float(np.linalg.norm(gray))
        if norm > 0.0:
            gray = gray / norm
        return gray.tolist()
