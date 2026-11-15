from django.contrib import admin
from .models import DetectionLog

@admin.register(DetectionLog)
class DetectionLogAdmin(admin.ModelAdmin):
    list_display = ('node_id', 'stream_id', 'track_id', 'label', 'action', 'confidence', 'timestamp')
    list_filter = ('action', 'label', 'node_id')
    search_fields = ('node_id', 'action', 'label')
