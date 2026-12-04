from django.conf import settings
from django.db import models


class Place(models.Model):
    name = models.CharField(max_length=160)
    slug = models.SlugField(unique=True)
    timezone = models.CharField(max_length=64, default='UTC')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class PlaceZone(models.Model):
    place = models.ForeignKey(Place, on_delete=models.CASCADE, related_name='zones')
    name = models.CharField(max_length=120)
    node_id = models.CharField(max_length=128, db_index=True)
    stream_id = models.PositiveIntegerField(default=0)
    polygon = models.JSONField(default=list, blank=True, help_text='Normalized polygon points for this camera view')
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['node_id', 'stream_id', 'name'], name='uniq_place_zone_camera_name')]

    def __str__(self):
        return f'{self.place}: {self.name}'


class PlaceSchedule(models.Model):
    place = models.ForeignKey(Place, on_delete=models.CASCADE, related_name='schedules')
    name = models.CharField(max_length=120)
    weekdays = models.JSONField(default=list, help_text='ISO weekdays: Monday=0 through Sunday=6')
    starts_at = models.TimeField()
    ends_at = models.TimeField()
    grace_period_minutes = models.PositiveIntegerField(default=0)
    effective_from = models.DateField(null=True, blank=True)
    effective_until = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f'{self.place}: {self.name}'


class ConductPolicy(models.Model):
    place = models.ForeignKey(Place, on_delete=models.CASCADE, related_name='policies')
    zone = models.ForeignKey(PlaceZone, null=True, blank=True, on_delete=models.CASCADE, related_name='policies')
    action_key = models.CharField(max_length=64)
    label = models.CharField(max_length=120)
    point_delta = models.IntegerField(default=0)
    schedule = models.ForeignKey(PlaceSchedule, null=True, blank=True, on_delete=models.SET_NULL)
    grace_period_minutes = models.PositiveIntegerField(default=0)
    cooldown_seconds = models.PositiveIntegerField(default=60)
    daily_cap = models.PositiveIntegerField(default=5)
    requires_human_review = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    effective_from = models.DateField(null=True, blank=True)
    effective_until = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['place', 'zone', 'action_key'], name='uniq_policy_place_zone_action')]

    def __str__(self):
        return f'{self.place}: {self.action_key} ({self.point_delta:+})'


class AttendanceRecord(models.Model):
    STATUS_CHOICES = [('on_time', 'On time'), ('late', 'Late'), ('manual', 'Manually recorded')]
    place = models.ForeignKey(Place, on_delete=models.PROTECT, related_name='attendance')
    schedule = models.ForeignKey(PlaceSchedule, on_delete=models.PROTECT, related_name='attendance')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    checked_in_at = models.DateTimeField()
    scheduled_start = models.DateTimeField()
    late_by_minutes = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='on_time')
    source = models.CharField(max_length=64, default='manual')
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='attendance_records_created')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'schedule', 'scheduled_start'], name='uniq_user_schedule_checkin')]

    def __str__(self):
        return f'{self.place} check-in {self.checked_in_at}'
