import hashlib
import hmac
import time
import logging
from django.conf import settings
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, OpenApiParameter

from .models import EdgeNode
from .serializers import (
    EdgeNodeSerializer,
    NodeRegisterSerializer,
    NodeHeartbeatSerializer,
    NodeAssignmentResponseSerializer,
)
from apps.core import state
from services.notification import NotificationService

log = logging.getLogger("cctv.nodes")


class EdgeNodeViewSet(viewsets.ModelViewSet):
    """CRUD ViewSet for Edge Nodes."""
    permission_classes = [AllowAny]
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
    permission_classes = [AllowAny]

    @extend_schema(
        request=NodeRegisterSerializer,
        responses={200: NodeAssignmentResponseSerializer},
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
    permission_classes = [AllowAny]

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
    permission_classes = [AllowAny]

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
    permission_classes = [AllowAny]

    def post(self, request):
        sig = request.headers.get('X-Node-Signature', '')
        secret = getattr(settings, 'NODE_HMAC_SECRET', '').encode('utf-8')
        expected = hmac.new(secret, request.body, hashlib.sha256).hexdigest()

        if not sig or not hmac.compare_digest(sig, expected):
            return Response(
                {'detail': 'Invalid or missing X-Node-Signature.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        node_id = request.data.get('node_id')
        events = request.data.get('events', [])
        if not node_id or not isinstance(events, list):
            return Response(
                {'detail': 'node_id and events list are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from tasks.celery_tasks import resolve_identity_and_score
        dispatched = 0
        for ev in events:
            payload = dict(ev)
            payload['node_id'] = node_id
            payload.setdefault('timestamp', request.data.get('timestamp'))
            resolve_identity_and_score.delay(payload)
            dispatched += 1

        return Response({'status': 'accepted', 'dispatched': dispatched}, status=status.HTTP_202_ACCEPTED)
