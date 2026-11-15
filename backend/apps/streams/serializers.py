from rest_framework import serializers
from .models import Stream, StreamStats

class StreamSerializer(serializers.ModelSerializer):
    assigned_node_id = serializers.CharField(source='assigned_node.node_id', read_only=True, allow_null=True)

    class Meta:
        model = Stream
        fields = ['id', 'url', 'name', 'assigned_node_id', 'is_active', 'created_at', 'updated_at']
        read_only_fields = ['id', 'name', 'created_at', 'updated_at']


class StreamStatsSerializer(serializers.ModelSerializer):
    stream_name = serializers.CharField(source='stream.name', read_only=True)
    node_id = serializers.CharField(source='node.node_id', read_only=True)

    class Meta:
        model = StreamStats
        fields = ['id', 'stream_name', 'node_id', 'stream_index', 'fps', 'model_ms', 'e2e_ms', 'last_frame_at', 'updated_at']


class AddStreamSerializer(serializers.Serializer):
    url = serializers.CharField(max_length=512, required=True)


class RemoveStreamSerializer(serializers.Serializer):
    url = serializers.CharField(max_length=512, required=True)


class AssignStreamSerializer(serializers.Serializer):
    url = serializers.CharField(max_length=512, required=True)
    node_id = serializers.CharField(max_length=128, required=True)
