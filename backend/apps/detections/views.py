import time
import logging
from pathlib import Path
from rest_framework import viewsets, status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import action
from rest_framework.parsers import BaseParser
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, OpenApiParameter

from .models import DetectionLog
from .serializers import DetectionLogSerializer, IngestDetectionsSerializer
from apps.core import state

log = logging.getLogger("cctv.detections")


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
    permission_classes = [AllowAny]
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
    permission_classes = [AllowAny]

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
    permission_classes = [AllowAny]
    queryset = DetectionLog.objects.all()
    serializer_class = DetectionLogSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['node_id', 'stream_id', 'action', 'label']

    @extend_schema(summary="Get latest real-time detections across all active streams")
    @action(detail=False, methods=['get'])
    def live(self, request):
        with state._lock:
            return Response(dict(state.latest_detections))
