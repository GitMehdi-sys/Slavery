import logging
from rest_framework import viewsets, status
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from .models import AlertLog
from .serializers import AlertLogSerializer, AlertItemSerializer
from apps.core import state

log = logging.getLogger("cctv.alerts")


class AlertViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Query historical and active alerts.
    """
    queryset = AlertLog.objects.all()
    serializer_class = AlertLogSerializer


class LiveAlertsView(APIView):
    """
    Get live active alerts list (latest 100, reversed: newest first).
    """
    @extend_schema(responses={200: AlertItemSerializer(many=True)}, summary="Get live alerts")
    def get(self, request):
        with state._lock:
            alerts_copy = list(reversed(state.alerts))
        return Response({"alerts": alerts_copy})


class ClearAlertsView(APIView):
    """
    Clear all live alerts.
    """
    @extend_schema(summary="Clear all alerts")
    def post(self, request):
        with state._lock:
            state.alerts.clear()
        log.info("Alerts cleared by user.")
        return Response({"status": "ok"})
