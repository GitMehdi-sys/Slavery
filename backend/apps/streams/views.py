import time
import logging
from django.core import signing
from django.http import StreamingHttpResponse
from rest_framework import viewsets, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from drf_spectacular.utils import extend_schema

from .models import Stream
from .serializers import (
    StreamSerializer,
    AddStreamSerializer,
    RemoveStreamSerializer,
    AssignStreamSerializer,
)
from apps.nodes.models import EdgeNode
from apps.core import state
from apps.core.permissions import FeedStreamPermission, IsSuperAdmin

log = logging.getLogger("cctv.streams")


class StreamFeedTokenView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, node_id, stream_id):
        token = signing.dumps({'node_id': node_id, 'stream_id': stream_id, 'user_id': request.user.pk}, salt='stream-feed')
        return Response({'token': token, 'expires_in': 60})


class StreamViewSet(viewsets.ModelViewSet):
    """
    CRUD ViewSet for streams. Used by Next.js and Flutter dashboards.
    """
    permission_classes = [IsAuthenticated]
    queryset = Stream.objects.all()
    serializer_class = StreamSerializer

    def get_permissions(self):
        return [IsSuperAdmin()]


class AddStreamView(APIView):
    """
    Add a new video stream/URL to the monitoring pool.
    Auto-assigns to an available edge node with spare capacity.
    """
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=AddStreamSerializer, summary="Add stream to pool")
    def post(self, request):
        serializer = AddStreamSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        url = serializer.validated_data["url"]

        with state._lock:
            state.stream_pool[url] = None
            log.info(f"Stream added: {url}")

            # Auto-assign to available node
            for nid, info in state.nodes.items():
                if info.get("status") == "online":
                    assigned = [u for u, n in state.stream_pool.items() if n == nid]
                    if len(assigned) < info.get("max_streams", 4):
                        state.stream_pool[url] = nid
                        log.info(f"Auto-assigned {url} -> {nid}")
                        name = url.replace("\\", "/").rstrip("/").split("/")[-1] or url
                        state.push_alert(
                            "stream_health", "info",
                            f"Stream auto-assigned to {nid}",
                            f"{name} is now being processed by {nid}",
                            node_id=nid,
                        )
                        break

            pool_snapshot = dict(state.stream_pool)

        # Sync to DB
        try:
            assigned_nid = pool_snapshot.get(url)
            node_obj = EdgeNode.objects.filter(node_id=assigned_nid).first() if assigned_nid else None
            Stream.objects.update_or_create(
                url=url,
                defaults={"assigned_node": node_obj, "is_active": True}
            )
        except Exception as e:
            log.warning(f"DB update failed for stream {url}: {e}")

        return Response({"status": "ok", "stream_pool": pool_snapshot})


class RemoveStreamView(APIView):
    """
    Remove a stream from the monitoring pool.
    """
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=RemoveStreamSerializer, summary="Remove stream from pool")
    def post(self, request):
        serializer = RemoveStreamSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        url = serializer.validated_data["url"]
        name = url.replace("\\", "/").rstrip("/").split("/")[-1] or url

        with state._lock:
            node_id = state.stream_pool.get(url)

            # Clean up cache
            if node_id:
                assigned = [u for u, nid in state.stream_pool.items() if nid == node_id]
                try:
                    sid = assigned.index(url)
                    state.stream_name_cache.pop(f"{node_id}:{sid}", None)
                except ValueError:
                    pass

            state.stream_pool.pop(url, None)

        log.info(f"Stream removed: {url}")
        state.push_alert(
            "stream_health", "warning",
            f"Stream removed: {name}",
            f"{name} removed from pool" + (f" — was on {node_id}" if node_id else ""),
            node_id=node_id,
            suggestion="Stream will no longer be processed. Re-add if needed." if node_id else None,
        )

        try:
            Stream.objects.filter(url=url).delete()
        except Exception as e:
            log.warning(f"DB delete failed for stream {url}: {e}")

        return Response({"status": "ok"})


class AssignStreamView(APIView):
    """
    Manually assign a stream to a specific edge node.
    """
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=AssignStreamSerializer, summary="Assign stream to edge node")
    def post(self, request):
        serializer = AssignStreamSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        url = serializer.validated_data["url"]
        node_id = serializer.validated_data["node_id"]

        with state._lock:
            if node_id not in state.nodes and not EdgeNode.objects.filter(node_id=node_id).exists():
                return Response({"error": f"Node '{node_id}' not registered"}, status=status.HTTP_404_NOT_FOUND)

            state.stream_pool[url] = node_id

        name = url.replace("\\", "/").rstrip("/").split("/")[-1] or url
        log.info(f"Assigned {url} -> {node_id}")

        state.push_alert(
            "stream_health", "info",
            f"Stream assigned to {node_id}",
            f"{name} is now being processed by {node_id}",
            node_id=node_id,
        )

        try:
            node_obj = EdgeNode.objects.filter(node_id=node_id).first()
            Stream.objects.update_or_create(
                url=url,
                defaults={"assigned_node": node_obj, "is_active": True}
            )
        except Exception as e:
            log.warning(f"DB assign failed for {url}: {e}")

        return Response({"status": "ok", "url": url, "node_id": node_id})


def _mjpeg_generator(node_id: str, stream_id: int):
    """
    Yields JPEG frames as multipart/x-mixed-replace boundary stream.
    Runs at up to 25-30 FPS.
    """
    key = f"{node_id}:{stream_id}"
    while True:
        frame = state.latest_frames.get(key)
        if frame:
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n"
                b"Content-Length: " + str(len(frame)).encode() + b"\r\n\r\n" +
                frame + b"\r\n"
            )
        time.sleep(0.04)


@api_view(['GET'])
@permission_classes([FeedStreamPermission])
def mjpeg_feed_view(request, node_id: str, stream_id: int):
    """
    Live annotated MJPEG video stream proxy.
    Used by Next.js <img /> tags and Flutter Image.network.
    """
    return StreamingHttpResponse(
        _mjpeg_generator(node_id, stream_id),
        content_type="multipart/x-mixed-replace; boundary=frame"
    )
