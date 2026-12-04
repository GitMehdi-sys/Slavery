import logging
from django.db.models import Q
from rest_framework import viewsets, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from .models import AlertLog
from .serializers import AlertLogSerializer, AlertItemSerializer
from apps.core import state
from apps.core.permissions import IsSuperAdmin

log = logging.getLogger("cctv.alerts")


class AlertViewSet(viewsets.ReadOnlyModelViewSet):
    """Query historical and active alerts."""
    permission_classes = [IsAuthenticated]
    queryset = AlertLog.objects.all()
    serializer_class = AlertLogSerializer

    def get_queryset(self):
        if getattr(self.request.user, 'is_superadmin', False):
            return AlertLog.objects.all()
        return AlertLog.objects.filter(is_broadcast=True)


class LiveAlertsView(APIView):
    """Get live active alerts list (latest 100, reversed: newest first)."""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: AlertItemSerializer(many=True)}, summary="Get live alerts")
    def get(self, request):
        with state._lock:
            alerts_copy = list(reversed(state.alerts))
        return Response({"alerts": alerts_copy})


class ClearAlertsView(APIView):
    """Clear all live alerts."""
    permission_classes = [IsSuperAdmin]

    @extend_schema(summary="Clear all alerts")
    def post(self, request):
        with state._lock:
            state.alerts.clear()
        log.info("Alerts cleared by user.")
        return Response({"status": "ok"})


class MyAlertsView(APIView):
    """Authenticated user inbox: targeted + broadcast alerts."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        alerts = AlertLog.objects.filter(
            Q(target_user=request.user) | Q(is_broadcast=True)
        ).order_by('-created_at')[:100]
        return Response(AlertLogSerializer(alerts, many=True).data)


class MarkAlertReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        alert = AlertLog.objects.filter(
            Q(target_user=request.user) | Q(is_broadcast=True),
            id=pk,
        ).first()
        if alert is None:
            return Response({'detail': 'Alert not found.'}, status=status.HTTP_404_NOT_FOUND)
        alert.is_read = True
        alert.save(update_fields=['is_read'])
        return Response({'status': 'read', 'id': alert.id})
