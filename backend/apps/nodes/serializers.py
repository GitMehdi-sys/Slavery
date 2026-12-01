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
