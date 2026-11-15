import time
import logging
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import action
from drf_spectacular.utils import extend_schema, OpenApiParameter

from .models import EdgeNode
from .serializers import (
    EdgeNodeSerializer,
    NodeRegisterSerializer,
    NodeHeartbeatSerializer,
    NodeAssignmentResponseSerializer,
)
from apps.core import state

log = logging.getLogger("cctv.nodes")


class EdgeNodeViewSet(viewsets.ModelViewSet):
    """
    CRUD ViewSet for Edge Nodes. Used by Next.js and Flutter dashboards.
    """
    queryset = EdgeNode.objects.all()
    serializer_class = EdgeNodeSerializer
    lookup_field = 'node_id'

    @extend_schema(summary="Get all edge nodes")
    def list(self, request, *args, **kwargs):
        # Sync with in-memory state for fresh live metrics
        with state._lock:
            cached_nodes = list(state.nodes.values())
        if cached_nodes:
            return Response({"nodes": cached_nodes})
        return super().list(request, *args, **kwargs)


class RegisterNodeView(APIView):
    """
    Register an edge node with the central server.
    Called by cctv_agent on startup.
    """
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

            # Clear stale stream name cache for this node
            stale_keys = [k for k in state.stream_name_cache if k.startswith(f"{node_id}:")]
            for k in stale_keys:
                del state.stream_name_cache[k]

            assigned = [url for url, nid in state.stream_pool.items() if nid == node_id]

        # Push appropriate alert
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

        # Async persist to DB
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

        log.info(f"Node registered: {node_id}")
        return Response({"status": "ok", "streams": assigned})


class HeartbeatView(APIView):
    """
    Heartbeat endpoint for edge nodes.
    Called periodically by cctv_agent reporter thread.
    """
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

        return Response({"status": "ok"})


class AssignmentView(APIView):
    """
    Retrieve stream assignments for a given edge node.
    """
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
