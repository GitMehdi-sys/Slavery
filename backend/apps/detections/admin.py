from django.contrib import admin
from .models import DetectionLog


@admin.register(DetectionLog)
class DetectionLogAdmin(admin.ModelAdmin):
    list_display = (
        'node_id', 'stream_id', 'track_id', 'label', 'action',
        'confidence', 'face_detected', 'resolved_user', 'resolved_anonymous', 'timestamp',
    )
    list_filter = ('action', 'label', 'node_id', 'face_detected')
    search_fields = ('node_id', 'action', 'label')
