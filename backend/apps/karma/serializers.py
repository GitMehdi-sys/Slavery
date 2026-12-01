from rest_framework import serializers
from services.storage import get_signed_snapshot_url
from .models import ScoringRule, KarmaTransaction, AdminKarmaOverride


class ScoringRuleSerializer(serializers.ModelSerializer):
    actionKey = serializers.CharField(source='action_key')
    pointDelta = serializers.IntegerField(source='point_delta')
    descriptionTemplate = serializers.CharField(source='description_template')
    cooldownSeconds = serializers.IntegerField(source='cooldown_seconds')
    dailyCap = serializers.IntegerField(source='daily_cap')
    isActive = serializers.BooleanField(source='is_active')

    class Meta:
        model = ScoringRule
        fields = [
            'id', 'actionKey', 'label', 'pointDelta', 'descriptionTemplate',
            'cooldownSeconds', 'dailyCap', 'isActive', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class KarmaTransactionSerializer(serializers.ModelSerializer):
    timestamp = serializers.DateTimeField(source='created_at', read_only=True)
    balanceAfter = serializers.IntegerField(source='balance_after', read_only=True)
    actionKey = serializers.CharField(source='rule.action_key', read_only=True)
    actionTitle = serializers.CharField(source='rule.label', read_only=True)
    nodeId = serializers.CharField(source='node_id', read_only=True)
    snapshotSignedUrl = serializers.SerializerMethodField()

    class Meta:
        model = KarmaTransaction
        fields = [
            'id', 'timestamp', 'delta', 'balanceAfter',
            'actionKey', 'actionTitle', 'description',
            'snapshotSignedUrl', 'nodeId',
        ]

    def get_snapshotSignedUrl(self, obj):
        return get_signed_snapshot_url(obj.snapshot_key)


class AdminKarmaOverrideSerializer(serializers.ModelSerializer):
    adminGamertag = serializers.CharField(source='admin.gamertag', read_only=True)
    targetName = serializers.SerializerMethodField()

    class Meta:
        model = AdminKarmaOverride
        fields = [
            'id', 'adminGamertag', 'targetName', 'delta',
            'reason', 'old_total', 'new_total', 'created_at',
        ]

    def get_targetName(self, obj):
        if obj.target_user:
            return obj.target_user.gamertag
        if obj.target_anonymous:
            return obj.target_anonymous.alias
        return 'Unknown'
