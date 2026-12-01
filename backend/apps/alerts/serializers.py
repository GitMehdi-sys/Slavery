from rest_framework import serializers
from .models import AlertLog


class AlertLogSerializer(serializers.ModelSerializer):
    isRead = serializers.BooleanField(source='is_read', read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = AlertLog
        fields = [
            'id', 'category', 'level', 'title', 'message',
            'node_id', 'stream_id', 'suggestion', 'is_broadcast',
            'isRead', 'createdAt', 'created_at',
        ]


class AlertItemSerializer(serializers.Serializer):
    category = serializers.CharField()
    level = serializers.CharField()
    title = serializers.CharField()
    message = serializers.CharField()
    node_id = serializers.CharField(allow_null=True)
    stream_id = serializers.IntegerField(allow_null=True)
    suggestion = serializers.CharField(allow_null=True)
    time = serializers.CharField()
    timestamp = serializers.FloatField()
