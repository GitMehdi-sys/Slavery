from rest_framework import serializers
from .models import DetectionLog

class DetectionLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = DetectionLog
        fields = ['id', 'node_id', 'stream_id', 'label', 'action', 'confidence', 'track_id', 'box', 'timestamp']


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
