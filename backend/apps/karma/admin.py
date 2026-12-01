from django.contrib import admin
from .models import ScoringRule, KarmaTransaction, AdminKarmaOverride


@admin.register(ScoringRule)
class ScoringRuleAdmin(admin.ModelAdmin):
    list_display = ('action_key', 'label', 'point_delta', 'cooldown_seconds', 'daily_cap', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('action_key', 'label')


@admin.register(KarmaTransaction)
class KarmaTransactionAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'anonymous_identity', 'rule', 'delta', 'balance_after', 'node_id', 'created_at')
    list_filter = ('rule', 'node_id')
    readonly_fields = ('user', 'anonymous_identity', 'rule', 'delta', 'description', 'snapshot_key', 'node_id', 'detection_log', 'balance_after', 'created_at')

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AdminKarmaOverride)
class AdminKarmaOverrideAdmin(admin.ModelAdmin):
    list_display = ('admin', 'target_user', 'target_anonymous', 'delta', 'old_total', 'new_total', 'created_at')
    readonly_fields = ('admin', 'target_user', 'target_anonymous', 'delta', 'reason', 'old_total', 'new_total', 'created_at')
