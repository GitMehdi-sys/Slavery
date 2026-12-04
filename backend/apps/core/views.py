import time
from pathlib import Path
from django.http import HttpResponse, JsonResponse
from rest_framework.permissions import AllowAny
from apps.core.permissions import IsSuperAdmin
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from apps.core import state

class StatsView(APIView):
    """
    Get aggregated system statistics.
    Primary polling/initial-load endpoint for React, Flutter, and web dashboard.
    """
    permission_classes = [IsSuperAdmin]

    @extend_schema(summary="Get real-time system metrics and stats")
    def get(self, request):
        with state._lock:
            data = {
                "nodes":             list(state.nodes.values()),
                "stream_pool":       dict(state.stream_pool),
                "stream_stats":      dict(state.stream_stats),
                "latest_detections": dict(state.latest_detections),
                "alert_count":       len(state.alerts),
                "server_time":       time.time(),
            }
        return Response(data)


class RootInfoView(APIView):
    """
    Root discovery endpoint.
    """
    permission_classes = [AllowAny]

    @extend_schema(summary="API Root & Status")
    def get(self, request):
        return Response({
            "name": "Distributed CCTV & HAR Monitoring System",
            "version": "2.0.0",
            "framework": "Django 6.x / Django REST Framework",
            "endpoints": {
                "api_v1": "/api/v1/",
                "docs": "/api/docs/",
                "schema": "/api/schema/",
                "websocket_dashboard": "ws://<host>/ws/dashboard/",
                "stats": "/api/v1/stats/",
                "nodes": "/api/v1/nodes/",
                "streams": "/api/v1/streams/",
                "detections": "/api/v1/detections/",
                "alerts": "/api/v1/alerts/",
                "admin": "/admin/",
                "dashboard_html": "/dashboard/",
            }
        })


def dashboard_html_view(request):
    """
    Serve the embedded CCTV Command Center dashboard HTML if accessed via web browser.
    """
    candidates = [
        Path(__file__).resolve().parent.parent.parent.parent / "central" / "dashboard.html",
        Path(__file__).resolve().parent.parent.parent / "templates" / "dashboard.html",
    ]
    for c in candidates:
        if c.exists():
            return HttpResponse(c.read_text(encoding="utf-8"), content_type="text/html")
    return HttpResponse("<h1>CCTV Command Center — Next.js frontend recommended.</h1>")
