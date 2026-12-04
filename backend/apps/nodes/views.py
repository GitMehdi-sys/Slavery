import time
import logging
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import BaseParser
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, OpenApiParameter

from .models import EdgeNode
from .serializers import (
    EdgeNodeSerializer,
    NodeRegisterSerializer,
    NodeRegisterResponseSerializer,
    NodeHeartbeatSerializer,
    NodeAssignmentResponseSerializer,
    NodeEventBatchSerializer,
    NodeEventBatchResponseSerializer,
)
from apps.core import state
from apps.core.permissions import SignedNodeRequest
from services.notification import NotificationService

log = logging.getLogger("cctv.nodes")


class RawEvidenceParser(BaseParser):
    media_type = '*/*'

    def parse(self, stream, media_type=None, parser_context=None):
        return stream.read()


class IngestEvidenceView(APIView):
    """Store one short image/video evidence object privately and return its opaque key."""
    permission_classes = [SignedNodeRequest]
    parser_classes = [RawEvidenceParser]
    max_upload_bytes = 32 * 1024 * 1024

    def post(self, request, node_id):
        if not EdgeNode.objects.filter(node_id=node_id).exists():
            return Response({'detail': 'Node is not registered.'}, status=status.HTTP_404_NOT_FOUND)
        declared_size = request.META.get('CONTENT_LENGTH')
        try:
            oversized = bool(declared_size) and int(declared_size) > self.max_upload_bytes
        except (TypeError, ValueError):
            return Response({'detail': 'Invalid Content-Length.'}, status=status.HTTP_400_BAD_REQUEST)
        if oversized:
            return Response({'detail': 'Evidence uploads are limited to 32 MiB.'}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        content_type = request.content_type or ''
        payload = request.data if isinstance(request.data, bytes) else request.body
        if len(payload) > self.max_upload_bytes:
            return Response({'detail': 'Evidence uploads are limited to 32 MiB.'}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        try:
            from services.storage import save_private_evidence
            key = save_private_evidence(payload, content_type)
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE)
        except Exception:
            log.exception('Private evidence storage failed for node %s', node_id)
            return Response({'detail': 'Could not store private evidence.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({'node_id': node_id, 'evidence_clip_key': key}, status=status.HTTP_201_CREATED)


class EdgeNodeViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only node directory; node registration/telemetry use dedicated endpoints."""
    permission_classes = [IsAuthenticated]
    queryset = EdgeNode.objects.all()
    serializer_class = EdgeNodeSerializer
    lookup_field = 'node_id'

    @extend_schema(summary="Get all edge nodes")
    def list(self, request, *args, **kwargs):
        with state._lock:
            cached_nodes = list(state.nodes.values())
        if cached_nodes:
            return Response({"nodes": cached_nodes})
        return super().list(request, *args, **kwargs)


class RegisterNodeView(APIView):
    """Register an edge node with the central server."""
    permission_classes = [SignedNodeRequest]

    @extend_schema(
        request=NodeRegisterSerializer,
        responses={200: NodeRegisterResponseSerializer},
        summary="Register an edge node"
    )
    def post(self, request):
        serializer = NodeRegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        node_id = data["node_id"]

        with state._lock:
            was_offline = node_id in state.nodes and state.nodes[node_id].get("status") == "offline"
            node_info = {
                "node_id":        node_id,
                "hostname":       data.get("hostname", "unknown"),
                "cpu_cores":      data.get("cpu_cores", 0),
                "physical_cores": data.get("physical_cores", 0),
                "ram_gb":         data.get("ram_gb", 0.0),
                "max_streams":    data.get("max_streams", 4),
                "platform":       data.get("platform", "unknown"),
                "registered_at":  time.time(),
                "last_seen":      time.time(),
                "cpu_pct":        0.0,
                "ram_pct":        0.0,
                "stream_count":   0,
                "avg_fps":        0.0,
                "status":         "online",
            }
            state.nodes[node_id] = node_info
            stale_keys = [k for k in state.stream_name_cache if k.startswith(f"{node_id}:")]
            for k in stale_keys:
                del state.stream_name_cache[k]
            assigned = [url for url, nid in state.stream_pool.items() if nid == node_id]

        if was_offline:
            state.push_alert(
                "node_health", "info",
                f"Node back online: {node_id}",
                f"{data.get('hostname')} reconnected successfully",
                node_id=node_id,
            )
        else:
            state.push_alert(
                "node_health", "info",
                f"New node connected: {node_id}",
                f"{data.get('hostname')} · {data.get('cpu_cores')} cores · {data.get('ram_gb')}GB RAM",
                node_id=node_id,
                suggestion="Add streams and assign them to this node from the dashboard",
            )

        try:
            EdgeNode.objects.update_or_create(
                node_id=node_id,
                defaults={
                    "hostname": data.get("hostname", "unknown"),
                    "cpu_cores": data.get("cpu_cores", 0),
                    "physical_cores": data.get("physical_cores", 0),
                    "ram_gb": data.get("ram_gb", 0.0),
                    "max_streams": data.get("max_streams", 4),
                    "platform": data.get("platform", "unknown"),
                    "status": "online",
                    "last_seen": timezone.now(),
                }
            )
        except Exception as e:
            log.warning(f"DB update failed for node {node_id}: {e}")

        return Response({"status": "ok", "streams": assigned})


class HeartbeatView(APIView):
    """Heartbeat endpoint for edge nodes."""
    permission_classes = [SignedNodeRequest]

    @extend_schema(
        request=NodeHeartbeatSerializer,
        responses={200: dict},
        summary="Edge node heartbeat"
    )
    def post(self, request):
        serializer = NodeHeartbeatSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        node_id = data["node_id"]

        with state._lock:
            if node_id not in state.nodes:
                state.nodes[node_id] = {
                    "node_id": node_id,
                    "hostname": "unknown",
                    "registered_at": time.time(),
                    "status": "online",
                    "cpu_cores": 0,
                    "physical_cores": 0,
                    "ram_gb": 0.0,
                    "max_streams": 4,
                    "platform": "unknown",
                }

            state.nodes[node_id].update({
                "last_seen":    time.time(),
                "cpu_pct":      data.get("cpu_pct", 0.0),
                "ram_pct":      data.get("ram_pct", 0.0),
                "stream_count": data.get("stream_count", 0),
                "avg_fps":      data.get("avg_fps", 0.0),
                "status":       "online",
            })

        try:
            EdgeNode.objects.filter(node_id=node_id).update(
                cpu_pct=data.get("cpu_pct", 0.0),
                ram_pct=data.get("ram_pct", 0.0),
                stream_count=data.get("stream_count", 0),
                avg_fps=data.get("avg_fps", 0.0),
                status="online",
                last_seen=timezone.now(),
            )
        except Exception:
            pass

        NotificationService().push_admin_event(
            "NODE_HEALTH",
            "node_health",
            {
                "nodeId": node_id,
                "cpuPct": data.get("cpu_pct", 0.0),
                "ramPct": data.get("ram_pct", 0.0),
                "avgFps": data.get("avg_fps", 0.0),
                "streamCount": data.get("stream_count", 0),
                "status": "online",
            },
        )

        return Response({"status": "ok"})


class AssignmentView(APIView):
    """Retrieve stream assignments for a given edge node."""
    permission_classes = [SignedNodeRequest]

    @extend_schema(
        parameters=[
            OpenApiParameter(name="node_id", description="Edge Node ID", required=True, type=str)
        ],
        responses={200: NodeAssignmentResponseSerializer},
        summary="Get stream assignments for an edge node"
    )
    def get(self, request):
        node_id = request.query_params.get("node_id")
        if not node_id:
            return Response({"error": "node_id required"}, status=status.HTTP_400_BAD_REQUEST)

        with state._lock:
            assigned = [url for url, nid in state.stream_pool.items() if nid == node_id]

        return Response({"node_id": node_id, "streams": assigned})


class BatchIngestView(APIView):
    """
    Authenticated HMAC batch event ingest from Edge CCTV Nodes.
    POST /api/v1/nodes/events/batch/
    Requires X-Node-Signature: HMAC-SHA256 hex digest of raw request body.
    """
    permission_classes = [SignedNodeRequest]

    @extend_schema(
        request=NodeEventBatchSerializer,
        responses={202: NodeEventBatchResponseSerializer},
        summary="Accept a signed edge event batch",
    )
    def post(self, request):
        serializer = NodeEventBatchSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        node_id = data['node_id']
        events = data['events']

        from tasks.celery_tasks import resolve_identity_and_score
        dispatched = 0
        for ev in events:
            payload = dict(ev)
            payload['node_id'] = node_id
            if payload.get('event_id'):
                payload['event_id'] = str(payload['event_id'])
            payload.setdefault('timestamp', data['timestamp'])
            resolve_identity_and_score.delay(payload)
            dispatched += 1

        return Response({'status': 'accepted', 'dispatched': dispatched}, status=status.HTTP_202_ACCEPTED)
