from django.contrib import admin
from .models import AlertLog

@admin.register(AlertLog)
class AlertLogAdmin(admin.ModelAdmin):
    list_display = ('level', 'title', 'category', 'node_id', 'stream_id', 'created_at')
    list_filter = ('level', 'category')
    search_fields = ('title', 'message', 'node_id')
