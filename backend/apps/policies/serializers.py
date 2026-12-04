from rest_framework import serializers
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from .models import AttendanceRecord, ConductPolicy, Place, PlaceSchedule, PlaceZone


class PlaceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Place
        fields = '__all__'
        read_only_fields = ['created_at']

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError:
            raise serializers.ValidationError('Use a valid IANA timezone name.')
        return value


class PlaceZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlaceZone
        fields = '__all__'


class PlaceScheduleSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlaceSchedule
        fields = '__all__'

    def validate_weekdays(self, value):
        if not value or any(not isinstance(day, int) or day < 0 or day > 6 for day in value):
            raise serializers.ValidationError('Provide at least one weekday from 0 (Monday) through 6 (Sunday).')
        return value


class ConductPolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = ConductPolicy
        fields = '__all__'

    def validate(self, attrs):
        place = attrs.get('place', getattr(self.instance, 'place', None))
        zone = attrs.get('zone', getattr(self.instance, 'zone', None))
        schedule = attrs.get('schedule', getattr(self.instance, 'schedule', None))
        if zone and zone.place_id != place.id:
            raise serializers.ValidationError({'zone': 'Zone must belong to the selected place.'})
        if schedule and schedule.place_id != place.id:
            raise serializers.ValidationError({'schedule': 'Schedule must belong to the selected place.'})
        if attrs.get('point_delta', getattr(self.instance, 'point_delta', 0)) < 0 and attrs.get('requires_human_review', getattr(self.instance, 'requires_human_review', True)) is False:
            raise serializers.ValidationError({'requires_human_review': 'Negative policies must always require human review.'})
        return attrs


class AttendanceRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttendanceRecord
        fields = '__all__'
        read_only_fields = ['user', 'checked_in_at', 'late_by_minutes', 'status', 'recorded_by', 'created_at']
