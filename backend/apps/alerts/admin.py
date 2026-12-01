from django.contrib import admin
from .models import AlertLog, AuditLog


@admin.register(AlertLog)
class AlertLogAdmin(admin.ModelAdmin):
    list_display = ('level', 'title', 'category', 'target_user', 'is_broadcast', 'is_read', 'node_id', 'created_at')
    list_filter = ('level', 'category', 'is_broadcast', 'is_read')
    search_fields = ('title', 'message', 'node_id')


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'admin', 'action_type', 'target_description', 'ip_address')
    list_filter = ('action_type',)
    search_fields = ('target_description', 'reason', 'admin__gamertag')
    readonly_fields = ('admin', 'action_type', 'target_description', 'old_value', 'new_value', 'reason', 'ip_address', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
