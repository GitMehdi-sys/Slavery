from django.contrib import admin
from .models import EdgeNode

@admin.register(EdgeNode)
class EdgeNodeAdmin(admin.ModelAdmin):
    list_display = ('node_id', 'hostname', 'status', 'cpu_pct', 'ram_pct', 'avg_fps', 'stream_count', 'last_seen')
    list_filter = ('status', 'platform')
    search_fields = ('node_id', 'hostname')
    readonly_fields = ('registered_at', 'updated_at', 'last_seen')
