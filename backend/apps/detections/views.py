import time
import logging
import mimetypes
import os
import tempfile
from pathlib import Path
from functools import lru_cache
import cv2
import numpy as np
from rest_framework import viewsets, status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser
from django.utils import timezone
from django.db import transaction
from rest_framework.parsers import BaseParser
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, OpenApiParameter

from .models import DetectionAppeal, DetectionAuditEvent, DetectionLog
from .serializers import DetectionAppealQueueSerializer, DetectionAppealSerializer, DetectionLogSerializer, IngestDetectionsSerializer
from apps.core import state
from apps.core.permissions import IsSuperAdmin, SignedNodeRequest

log = logging.getLogger("cctv.detections")

TEMPORAL_REVIEW_ACTIONS = {'cleaning', 'littering', 'fighting', 'helping', 'holding_door', 'removing_item'}


def _evidence_approval_error(detection):
    from services.storage import private_evidence_exists
    if not private_evidence_exists(detection.evidence_clip_key):
        return 'Review is blocked until authorized evidence is available.'
    if detection.action in TEMPORAL_REVIEW_ACTIONS:
        evidence_type, _ = mimetypes.guess_type(detection.evidence_clip_key)
        if evidence_type not in ('video/mp4', 'video/webm') or not detection.event_start or not detection.event_end or detection.track_id < 0:
            return 'This action requires a video clip, event start/end, and actor track before approval.'
        if detection.action == 'removing_item' and not detection.object_tracks:
            return 'Removing an item requires relevant object tracks before approval.'
    return None


class RawImageParser(BaseParser):
    """Parser for raw binary JPEG image payloads."""
    media_type = 'image/jpeg'

    def parse(self, stream, media_type=None, parser_context=None):
        return stream.read()


class IngestFrameView(APIView):
    """
    Ingest raw annotated frame from edge node.
    URL parameters: ?node_id=<node_id>&stream_id=<stream_id>
    Body: raw JPEG bytes.
    """
    permission_classes = [SignedNodeRequest]
    parser_classes = [RawImageParser]

    @extend_schema(
        parameters=[
            OpenApiParameter(name="node_id", description="Edge Node ID", required=True, type=str),
            OpenApiParameter(name="stream_id", description="Stream ID (0, 1, ...)", required=True, type=int),
        ],
        summary="Ingest raw video frame"
    )
    def post(self, request):
        node_id = request.query_params.get("node_id")
        stream_id = request.query_params.get("stream_id")

        if not node_id or stream_id is None:
            return Response({"error": "node_id and stream_id query params required"}, status=status.HTTP_400_BAD_REQUEST)

        # request.data is bytes due to RawImageParser; fall back to request.body if needed
        jpeg_bytes = request.data if isinstance(request.data, (bytes, bytearray)) else request.body

        key = f"{node_id}:{stream_id}"
        state.latest_frames[key] = jpeg_bytes

        return Response({"status": "ok"})


class IngestDetectionsView(APIView):
    """
    Ingest detection metadata (labels, actions, bounding boxes, latencies) from edge nodes.
    """
    permission_classes = [SignedNodeRequest]

    @extend_schema(request=IngestDetectionsSerializer, summary="Ingest detection metadata")
    def post(self, request):
        serializer = IngestDetectionsSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        node_id = data["node_id"]
        stream_id = data["stream_id"]
        key = f"{node_id}:{stream_id}"
        detections = data.get("detections", [])

        # Update in-memory real-time state
        with state._lock:
            state.latest_detections[key] = detections
            resolved_name = state.get_stream_name(node_id, stream_id)
            state.stream_name_cache[key] = resolved_name

            state.stream_stats[key] = {
                "fps":         data.get("fps", 0.0),
                "model_ms":    data.get("model_ms", 0.0),
                "e2e_ms":      data.get("e2e_ms", 0.0),
                "timestamp":   time.time(),  # Server timestamp prevents clock skew
                "node_id":     node_id,
                "stream_id":   stream_id,
                "stream_name": resolved_name,
            }

            # Accumulate detection counts for periodic 60s summary
            for det in detections:
                label = det.get("label", "unknown")
                action = det.get("action", "unknown")
                state.detection_counts[key][label] += 1
                if action != "unknown":
                    state.detection_counts[key][f"action_{action}"] += 1

        # Save snapshot if recording enabled
        if state.RECORDING_ENABLED and detections:
            frame_bytes = state.latest_frames.get(key)
            if frame_bytes:
                _save_snapshot(node_id, stream_id, frame_bytes)

        return Response({"status": "ok"})


@lru_cache(maxsize=1)
def _load_test_detector():
    """Load the checked-in general object detector once for admin upload tests."""
    from django.conf import settings
    from ultralytics import YOLO

    model_path = Path(settings.BASE_DIR).parent / 'src' / 'models' / 'yolo11n.pt'
    return YOLO(str(model_path))


class UploadDetectionTestView(APIView):
    """Run person/object detection on an admin-uploaded image or video, without saving it."""
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser]

    MAX_BYTES = 32 * 1024 * 1024
    MAX_VIDEO_FRAMES = 60
    VIDEO_SAMPLE_SECONDS = 1.0

    def post(self, request):
        media = request.FILES.get('media')
        if media is None:
            return Response({'detail': 'Choose an image or video file.'}, status=status.HTTP_400_BAD_REQUEST)
        if media.size > self.MAX_BYTES:
            return Response({'detail': 'File is too large. Maximum size is 32 MB.'}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)

        content_type = (media.content_type or '').lower()
        if content_type.startswith('image/'):
            raw = np.frombuffer(media.read(), dtype=np.uint8)
            frame = cv2.imdecode(raw, cv2.IMREAD_COLOR)
            if frame is None:
                return Response({'detail': 'Could not read this image.'}, status=status.HTTP_400_BAD_REQUEST)
            try:
                result = _load_test_detector().predict(frame, verbose=False, device='cpu')[0]
            except ImportError:
                return self._model_unavailable()
            except Exception:
                log.exception('Uploaded image detection failed')
                return Response({'detail': 'The detector could not process this image.'}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
            height, width = frame.shape[:2]
            return Response({
                'media_type': 'image', 'width': width, 'height': height,
                'frames': [self._serialize_frame(result, 0)],
                'message': 'Person and object detection only. This model does not classify conduct, assign ratings, or identify people.',
            })

        if not content_type.startswith('video/'):
            return Response({'detail': 'Upload a supported image or video.'}, status=status.HTTP_400_BAD_REQUEST)

        suffix = Path(media.name or '').suffix[:12] or '.video'
        temp_path = None
        cap = None
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
                temp_path = temp_file.name
                for chunk in media.chunks():
                    temp_file.write(chunk)
            cap = cv2.VideoCapture(temp_path)
            if not cap.isOpened():
                return Response({'detail': 'Could not open this video. Try MP4 or WebM.'}, status=status.HTTP_400_BAD_REQUEST)
            fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
            frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
            if frame_count <= 0:
                return Response({'detail': 'This video has no readable frames.'}, status=status.HTTP_400_BAD_REQUEST)
            duration = frame_count / fps if fps > 0 else 0.0
            sample_count = min(self.MAX_VIDEO_FRAMES, max(1, int(duration / self.VIDEO_SAMPLE_SECONDS) + 1))
            stride = max(1, int(frame_count / sample_count))
            detector = _load_test_detector()
            frames = []
            frame_index = 0
            while len(frames) < self.MAX_VIDEO_FRAMES:
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
                ok, frame = cap.read()
                if not ok:
                    break
                result = detector.predict(frame, verbose=False, device='cpu')[0]
                timestamp_ms = int((frame_index / fps * 1000) if fps > 0 else 0)
                frames.append(self._serialize_frame(result, timestamp_ms))
                frame_index += stride
                if frame_index >= frame_count:
                    break
            if not frames:
                return Response({'detail': 'Could not read any frames from this video.'}, status=status.HTTP_400_BAD_REQUEST)
            height, width = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)), int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            return Response({
                'media_type': 'video', 'width': width, 'height': height,
                'duration_ms': int(duration * 1000), 'frames': frames,
                'message': 'Person and object detection only. This model does not classify conduct, assign ratings, or identify people.',
            })
        except ImportError:
            return self._model_unavailable()
        except Exception:
            log.exception('Uploaded video detection failed')
            return Response({'detail': 'The detector could not process this video.'}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        finally:
            if cap is not None:
                cap.release()
            if temp_path and os.path.exists(temp_path):
                os.unlink(temp_path)

    @staticmethod
    def _serialize_frame(result, timestamp_ms):
        detections = []
        boxes = getattr(result, 'boxes', None)
        if boxes is not None:
            names = result.names
            for box in boxes:
                x1, y1, x2, y2 = [round(float(value), 2) for value in box.xyxy[0].tolist()]
                class_id = int(box.cls[0].item())
                detections.append({
                    'label': str(names.get(class_id, class_id) if isinstance(names, dict) else names[class_id]),
                    'confidence': round(float(box.conf[0].item()), 4),
                    'box': [x1, y1, x2, y2],
                })
        return {'timestamp_ms': timestamp_ms, 'detections': detections}

    @staticmethod
    def _model_unavailable():
        return Response(
            {'detail': 'The upload detector needs Ultralytics and OpenCV installed in the Django environment.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


def _save_snapshot(node_id, stream_id, jpeg_bytes):
    ts = time.strftime("%Y%m%d_%H%M%S")
    path = state.RECORDING_DIR / f"{node_id}_stream{stream_id}_{ts}.jpg"
    try:
        path.write_bytes(jpeg_bytes)
        log.info(f"Snapshot saved: {path}")
    except Exception as e:
        log.warning(f"Snapshot failed: {e}")


class DetectionLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Query historical human activity detections.
    Supports filtering by node_id, stream_id, action, label.
    """
    permission_classes = [IsAuthenticated]
    serializer_class = DetectionLogSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['node_id', 'stream_id', 'action', 'label']

    def get_queryset(self):
        if getattr(self.request.user, 'is_superadmin', False):
            return DetectionLog.objects.prefetch_related('audit_events').all()
        return DetectionLog.objects.filter(resolved_user=self.request.user)

    @extend_schema(summary="Get latest real-time detections across all active streams")
    @action(detail=False, methods=['get'])
    def live(self, request):
        if not getattr(request.user, 'is_superadmin', False):
            return Response({'detail': 'SuperAdmin access required.'}, status=status.HTTP_403_FORBIDDEN)
        with state._lock:
            return Response(dict(state.latest_detections))


class DetectionReviewView(APIView):
    """Human decision gate for conduct findings and any related karma change."""
    permission_classes = [IsSuperAdmin]

    @transaction.atomic
    def post(self, request, pk):
        detection = DetectionLog.objects.select_for_update().filter(pk=pk).first()
        if detection is None:
            return Response({'detail': 'Detection not found.'}, status=status.HTTP_404_NOT_FOUND)
        decision = request.data.get('decision')
        reason = str(request.data.get('reason', '')).strip()
        if decision not in ('approved', 'rejected') or not reason:
            return Response({'detail': 'decision must be approved or rejected and reason is required.'}, status=status.HTTP_400_BAD_REQUEST)
        if detection.review_status != 'pending':
            return Response({'detail': 'This event has already been reviewed.'}, status=status.HTTP_409_CONFLICT)
        if decision == 'approved':
            evidence_error = _evidence_approval_error(detection)
            if evidence_error:
                return Response({'detail': evidence_error}, status=status.HTTP_409_CONFLICT)

        detection.review_status = decision
        detection.reviewed_by = request.user
        detection.reviewed_at = timezone.now()
        detection.review_reason = reason
        detection.save(update_fields=['review_status', 'reviewed_by', 'reviewed_at', 'review_reason'])
        details = {'decision': decision, 'reason': reason, 'karma_delta': 0}

        # Score against the policy snapshot selected by the event pipeline. Later
        # policy edits cannot silently change the meaning of an older event.
        if decision == 'approved' and (detection.resolved_user_id or detection.resolved_anonymous_id):
            from apps.policies.models import ConductPolicy
            from services.karma_engine import KarmaEngineService
            policy = ConductPolicy.objects.select_for_update().select_related('place').filter(
                pk=detection.policy_id, is_active=True, place__is_active=True,
            ).first() if detection.policy_id else None
            evaluation = detection.policy_evaluation or {}
            delta = int(evaluation.get('point_delta', 0))
            if policy and evaluation.get('applicable') and delta:
                from datetime import timedelta
                recent_reviews = DetectionAuditEvent.objects.filter(
                    event_type='review_approved', details__policy_id=policy.id, details__scored=True,
                )
                cooldown = int(evaluation.get('cooldown_seconds') or 0)
                daily_cap = int(evaluation.get('daily_cap') or 0)
                if cooldown and recent_reviews.filter(created_at__gte=timezone.now() - timedelta(seconds=cooldown)).exists():
                    details['policy_limit'] = 'cooldown'
                elif daily_cap and recent_reviews.filter(created_at__date=timezone.localdate()).count() >= daily_cap:
                    details['policy_limit'] = 'daily_cap'
                else:
                    target_type = 'user' if detection.resolved_user_id else 'anonymous'
                    target_id = detection.resolved_user_id or detection.resolved_anonymous_id
                    result = KarmaEngineService().apply_manual_override(
                        admin=request.user, target_type=target_type, target_id=target_id,
                        delta=delta,
                        reason=f"Approved conduct event {detection.event_id}: {reason}",
                    )
                    details.update({'karma_delta': delta, 'policy_id': policy.id, 'override_id': result.get('override_id'), 'scored': True})
        DetectionAuditEvent.objects.create(detection=detection, actor=request.user, event_type=f'review_{decision}', details=details)
        return Response({'status': decision, 'detection_id': detection.id, 'karma_delta': details['karma_delta']})


class DetectionReviewQueueView(ListAPIView):
    permission_classes = [IsSuperAdmin]
    serializer_class = DetectionLogSerializer
    queryset = DetectionLog.objects.filter(review_status='pending').select_related('resolved_user', 'resolved_anonymous').prefetch_related('audit_events').order_by('timestamp', 'id')


class DetectionAppealQueueView(ListAPIView):
    permission_classes = [IsSuperAdmin]
    serializer_class = DetectionAppealQueueSerializer
    queryset = DetectionAppeal.objects.filter(status='pending').select_related(
        'detection', 'detection__resolved_user', 'detection__resolved_anonymous', 'appellant',
    ).prefetch_related('detection__audit_events').order_by('created_at', 'id')


class DetectionAuditHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        visible = DetectionLog.objects.filter(pk=pk)
        if not getattr(request.user, 'is_superadmin', False):
            visible = visible.filter(resolved_user=request.user)
        if not visible.exists():
            return Response({'detail': 'Detection not found.'}, status=status.HTTP_404_NOT_FOUND)
        events = DetectionAuditEvent.objects.filter(detection_id=pk).select_related('actor').order_by('created_at', 'id')
        return Response([{
            'id': event.id,
            'event_type': event.event_type,
            'actor': getattr(event.actor, 'gamertag', None),
            'details': event.details,
            'created_at': event.created_at,
        } for event in events])


class DetectionAppealView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        detection = DetectionLog.objects.select_for_update().filter(pk=pk, resolved_user=request.user).first()
        if detection is None:
            return Response({'detail': 'Appealable event not found.'}, status=status.HTTP_404_NOT_FOUND)
        if detection.review_status != 'approved':
            return Response({'detail': 'Only approved events can be appealed.'}, status=status.HTTP_409_CONFLICT)
        if detection.appeals.exists():
            return Response({'detail': 'An appeal has already been filed for this event.'}, status=status.HTTP_409_CONFLICT)
        serializer = DetectionAppealSerializer(data={'detection': detection.id, 'reason': request.data.get('reason', '')})
        serializer.is_valid(raise_exception=True)
        appeal = serializer.save(appellant=request.user)
        DetectionAuditEvent.objects.create(detection=detection, actor=request.user, event_type='appeal_created', details={'appeal_id': appeal.id, 'reason': appeal.reason})
        return Response(DetectionAppealSerializer(appeal).data, status=status.HTTP_201_CREATED)


class DetectionAppealResolutionView(APIView):
    permission_classes = [IsSuperAdmin]

    @transaction.atomic
    def post(self, request, pk):
        appeal = DetectionAppeal.objects.select_for_update().select_related('detection', 'appellant').filter(pk=pk, status='pending').first()
        if appeal is None:
            return Response({'detail': 'Pending appeal not found.'}, status=status.HTTP_404_NOT_FOUND)
        decision = request.data.get('decision')
        resolution = str(request.data.get('resolution', '')).strip()
        if decision not in ('upheld', 'reversed') or not resolution:
            return Response({'detail': 'decision must be upheld or reversed and resolution is required.'}, status=status.HTTP_400_BAD_REQUEST)
        if decision == 'upheld':
            evidence_error = _evidence_approval_error(appeal.detection)
            if evidence_error:
                return Response({'detail': evidence_error}, status=status.HTTP_409_CONFLICT)
        appeal.status = decision
        appeal.resolution = resolution
        appeal.reviewed_by = request.user
        appeal.resolved_at = timezone.now()
        appeal.save(update_fields=['status', 'resolution', 'reviewed_by', 'resolved_at'])
        if decision == 'reversed':
            from apps.karma.models import AdminKarmaOverride
            from services.karma_engine import KarmaEngineService
            prior = AdminKarmaOverride.objects.filter(target_user=appeal.appellant, reason__contains=str(appeal.detection.event_id)).first()
            if prior:
                KarmaEngineService().apply_manual_override(
                    admin=request.user, target_type='user', target_id=appeal.appellant_id,
                    delta=-prior.delta,
                    reason=f"Appeal {appeal.id} reversed event {appeal.detection.event_id}: {resolution}",
                )
            appeal.detection.review_status = 'rejected'
            appeal.detection.reviewed_by = request.user
            appeal.detection.reviewed_at = timezone.now()
            appeal.detection.review_reason = f"Appeal reversed: {resolution}"
            appeal.detection.save(update_fields=['review_status', 'reviewed_by', 'reviewed_at', 'review_reason'])
        DetectionAuditEvent.objects.create(detection=appeal.detection, actor=request.user, event_type=f'appeal_{decision}', details={'appeal_id': appeal.id, 'resolution': resolution})
        return Response(DetectionAppealSerializer(appeal).data)
