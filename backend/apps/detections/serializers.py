from rest_framework import serializers
import mimetypes
from services.storage import get_signed_snapshot_url, private_evidence_exists
from .models import DetectionAppeal, DetectionLog

class DetectionLogSerializer(serializers.ModelSerializer):
    evidence_url = serializers.SerializerMethodField()
    evidence_media_type = serializers.SerializerMethodField()
    evidence_available = serializers.SerializerMethodField()
    resolved_identity = serializers.SerializerMethodField()
    agents = serializers.SerializerMethodField()

    class Meta:
        model = DetectionLog
        fields = ['id', 'event_id', 'node_id', 'stream_id', 'label', 'action', 'confidence', 'track_id', 'box', 'timestamp', 'event_start', 'event_end', 'object_tracks', 'temporal_model', 'policy_evaluation', 'agents', 'evidence_url', 'evidence_media_type', 'evidence_available', 'resolved_identity', 'review_status', 'reviewed_at', 'review_reason']

    def get_agents(self, obj):
        request = self.context.get('request')
        if not request or not getattr(request.user, 'is_superadmin', False):
            return []
        for event in obj.audit_events.all():
            if event.event_type == 'created':
                return event.details.get('agents', [])
        return []

    def _evidence_exists(self, obj):
        cache = self.context.setdefault('_evidence_exists_cache', {})
        if obj.evidence_clip_key not in cache:
            cache[obj.evidence_clip_key] = private_evidence_exists(obj.evidence_clip_key)
        return cache[obj.evidence_clip_key]

    def get_evidence_available(self, obj):
        return self._evidence_exists(obj)

    def get_evidence_url(self, obj):
        if not self._evidence_exists(obj):
            return None
        return get_signed_snapshot_url(obj.evidence_clip_key, ttl_seconds=300)

    def get_evidence_media_type(self, obj):
        return mimetypes.guess_type(obj.evidence_clip_key)[0] if obj.evidence_clip_key else None

    def get_resolved_identity(self, obj):
        request = self.context.get('request')
        if not request or not getattr(request.user, 'is_superadmin', False):
            return None
        if obj.resolved_user_id:
            return obj.resolved_user.gamertag
        if obj.resolved_anonymous_id:
            return obj.resolved_anonymous.alias
        return 'Unresolved'


class SingleDetectionSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=64, default="person")
    action = serializers.CharField(max_length=64, default="unknown")
    conf = serializers.FloatField(default=0.0)
    track_id = serializers.IntegerField(default=-1)
    box = serializers.ListField(child=serializers.FloatField(), required=False, default=list)


class IngestDetectionsSerializer(serializers.Serializer):
    node_id = serializers.CharField(max_length=128, required=True)
    stream_id = serializers.IntegerField(required=True)
    fps = serializers.FloatField(required=False, default=0.0)
    model_ms = serializers.FloatField(required=False, default=0.0)
    e2e_ms = serializers.FloatField(required=False, default=0.0)
    timestamp = serializers.FloatField(required=False, default=0.0)
    detections = SingleDetectionSerializer(many=True, required=False, default=list)


class DetectionAppealSerializer(serializers.ModelSerializer):
    class Meta:
        model = DetectionAppeal
        fields = ['id', 'detection', 'reason', 'status', 'resolution', 'created_at', 'resolved_at']
        read_only_fields = ['id', 'status', 'resolution', 'created_at', 'resolved_at']


class DetectionAppealQueueSerializer(serializers.ModelSerializer):
    detection = DetectionLogSerializer(read_only=True)
    appellant_name = serializers.CharField(source='appellant.gamertag', read_only=True)

    class Meta:
        model = DetectionAppeal
        fields = ['id', 'detection', 'appellant_name', 'reason', 'status', 'created_at']
