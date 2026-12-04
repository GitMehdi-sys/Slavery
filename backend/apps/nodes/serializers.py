from rest_framework import serializers
from .models import EdgeNode


class EdgeNodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = EdgeNode
        fields = [
            'id', 'node_id', 'hostname', 'cpu_cores', 'physical_cores',
            'ram_gb', 'max_streams', 'platform', 'status', 'is_active',
            'cpu_pct', 'ram_pct', 'stream_count', 'avg_fps',
            'last_seen', 'registered_at', 'updated_at'
        ]
        read_only_fields = ['id', 'registered_at', 'updated_at']


class NodeRegisterSerializer(serializers.Serializer):
    node_id = serializers.CharField(max_length=128, required=True)
    hostname = serializers.CharField(max_length=256, required=False, default="unknown")
    cpu_cores = serializers.IntegerField(required=False, default=0)
    physical_cores = serializers.IntegerField(required=False, default=0)
    ram_gb = serializers.FloatField(required=False, default=0.0)
    max_streams = serializers.IntegerField(required=False, default=4)
    platform = serializers.CharField(max_length=64, required=False, default="unknown")


class NodeRegisterResponseSerializer(serializers.Serializer):
    status = serializers.CharField()
    streams = serializers.ListField(child=serializers.CharField())


class NodeHeartbeatSerializer(serializers.Serializer):
    node_id = serializers.CharField(max_length=128, required=True)
    cpu_pct = serializers.FloatField(required=False, default=0.0)
    ram_pct = serializers.FloatField(required=False, default=0.0)
    stream_count = serializers.IntegerField(required=False, default=0)
    avg_fps = serializers.FloatField(required=False, default=0.0)
    timestamp = serializers.FloatField(required=False, default=0.0)


class NodeAssignmentResponseSerializer(serializers.Serializer):
    node_id = serializers.CharField()
    streams = serializers.ListField(child=serializers.CharField())


class NodeEventSerializer(serializers.Serializer):
    event_id = serializers.UUIDField(required=False)
    stream_id = serializers.IntegerField(min_value=0)
    track_id = serializers.IntegerField(required=False, default=-1)
    label = serializers.CharField(max_length=64, required=False, default="person")
    action_detected = serializers.CharField(max_length=64, required=False, default="unknown")
    confidence = serializers.FloatField(min_value=0.0, max_value=1.0, required=False, default=0.0)
    face_detected = serializers.BooleanField(required=False, default=False)
    face_embedding = serializers.ListField(
        child=serializers.FloatField(), required=False, allow_null=True
    )
    bbox = serializers.ListField(
        child=serializers.FloatField(), min_length=4, max_length=4,
        required=False, default=list,
    )
    snapshot_base64 = serializers.CharField(
        max_length=2_000_000, required=False, allow_blank=True, default=""
    )
    event_start = serializers.DateTimeField(required=False, allow_null=True)
    event_end = serializers.DateTimeField(required=False, allow_null=True)
    object_tracks = serializers.ListField(child=serializers.DictField(), required=False, default=list)
    temporal_model = serializers.CharField(max_length=128, required=False, allow_blank=True, default='')
    evidence_clip_key = serializers.CharField(max_length=512, required=False, allow_blank=True, default='')

    def validate(self, attrs):
        start, end = attrs.get('event_start'), attrs.get('event_end')
        if start and end and end < start:
            raise serializers.ValidationError('event_end must not be earlier than event_start.')
        key = attrs.get('evidence_clip_key', '')
        if key and (not key.startswith(('evidence/', 'snapshots/')) or '..' in key.split('/')):
            raise serializers.ValidationError({'evidence_clip_key': 'Use an opaque evidence key returned by the private evidence ingest endpoint.'})
        return attrs


class NodeEventBatchSerializer(serializers.Serializer):
    node_id = serializers.CharField(max_length=128)
    timestamp = serializers.FloatField(required=False, default=0.0)
    events = serializers.ListField(
        child=NodeEventSerializer(), min_length=1, max_length=256
    )


class NodeEventBatchResponseSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=("accepted",))
    dispatched = serializers.IntegerField(min_value=0)
