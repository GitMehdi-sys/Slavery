from django.contrib import admin
from .models import Stream, StreamStats

@admin.register(Stream)
class StreamAdmin(admin.ModelAdmin):
    list_display = ('name', 'url', 'assigned_node', 'is_active', 'created_at')
    list_filter = ('is_active', 'assigned_node')
    search_fields = ('name', 'url')

@admin.register(StreamStats)
class StreamStatsAdmin(admin.ModelAdmin):
    list_display = ('stream', 'node', 'stream_index', 'fps', 'model_ms', 'e2e_ms', 'updated_at')
    list_filter = ('node',)
