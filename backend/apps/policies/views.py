from datetime import datetime
from zoneinfo import ZoneInfo
from django.utils import timezone
from django.db import IntegrityError
from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.core.permissions import IsSuperAdmin
from .models import AttendanceRecord, ConductPolicy, Place, PlaceSchedule, PlaceZone
from .serializers import AttendanceRecordSerializer, ConductPolicySerializer, PlaceScheduleSerializer, PlaceSerializer, PlaceZoneSerializer


class AdminManagedViewSet(viewsets.ModelViewSet):
    permission_classes = [IsSuperAdmin]


class PlaceViewSet(AdminManagedViewSet):
    queryset = Place.objects.all()
    serializer_class = PlaceSerializer


class PlaceZoneViewSet(AdminManagedViewSet):
    queryset = PlaceZone.objects.select_related('place').all()
    serializer_class = PlaceZoneSerializer


class PlaceScheduleViewSet(AdminManagedViewSet):
    queryset = PlaceSchedule.objects.select_related('place').all()
    serializer_class = PlaceScheduleSerializer


class ConductPolicyViewSet(AdminManagedViewSet):
    queryset = ConductPolicy.objects.select_related('place', 'zone', 'schedule').all()
    serializer_class = ConductPolicySerializer


class AttendanceCheckInView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = AttendanceRecordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        schedule = serializer.validated_data['schedule']
        place = serializer.validated_data['place']
        if schedule.place_id != place.id or not schedule.is_active or not place.is_active:
            return Response({'detail': 'An active schedule belonging to this place is required.'}, status=status.HTTP_400_BAD_REQUEST)
        checked_in = timezone.now()
        local_time = checked_in.astimezone(ZoneInfo(place.timezone))
        if local_time.weekday() not in schedule.weekdays:
            return Response({'detail': 'No schedule is active for this weekday.'}, status=status.HTTP_400_BAD_REQUEST)
        if schedule.effective_from and local_time.date() < schedule.effective_from:
            return Response({'detail': 'This schedule is not effective yet.'}, status=status.HTTP_400_BAD_REQUEST)
        if schedule.effective_until and local_time.date() > schedule.effective_until:
            return Response({'detail': 'This schedule has expired.'}, status=status.HTTP_400_BAD_REQUEST)
        scheduled_local = local_time.replace(hour=schedule.starts_at.hour, minute=schedule.starts_at.minute, second=0, microsecond=0)
        scheduled_start = scheduled_local.astimezone(checked_in.tzinfo)
        late_minutes = max(0, int((checked_in - scheduled_start).total_seconds() // 60))
        effective_grace = schedule.grace_period_minutes
        is_late = late_minutes > effective_grace
        try:
            record = AttendanceRecord.objects.create(
                place=place, schedule=schedule, user=request.user,
                checked_in_at=checked_in, scheduled_start=scheduled_start,
                late_by_minutes=late_minutes if is_late else 0,
                status='late' if is_late else 'on_time', source='user_check_in',
                recorded_by=request.user,
            )
        except IntegrityError:
            return Response({'detail': 'A check-in is already recorded for this scheduled shift.'}, status=status.HTTP_409_CONFLICT)
        return Response(AttendanceRecordSerializer(record).data, status=status.HTTP_201_CREATED)
