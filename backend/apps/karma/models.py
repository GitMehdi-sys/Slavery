from django.conf import settings
from django.db import models


class ScoringRule(models.Model):
    """
    Configurable rule that maps a detected action to a karma delta.
    SuperAdmin manages these in real-time via the Admin API.
    """
    action_key           = models.CharField(max_length=64, unique=True, db_index=True)
    label                = models.CharField(max_length=128)
    point_delta          = models.IntegerField()
    description_template = models.CharField(max_length=256)
    cooldown_seconds     = models.IntegerField(default=60)
    daily_cap            = models.IntegerField(default=5)
    is_active            = models.BooleanField(default=True, db_index=True)

    created_at           = models.DateTimeField(auto_now_add=True)
    updated_at           = models.DateTimeField(auto_now=True)
    created_by           = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='created_rules'
    )

    class Meta:
        verbose_name = 'Scoring Rule'
        ordering = ['action_key']

    def __str__(self):
        sign = '+' if self.point_delta > 0 else ''
        return f"{self.action_key} -> {sign}{self.point_delta} pts"


class KarmaTransaction(models.Model):
    """
    Immutable record of every karma point change.
    Source of truth for user timelines, anonymous history, and audit.
    """
    user               = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='karma_transactions'
    )
    anonymous_identity = models.ForeignKey(
        'identity.AnonymousIdentity', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='karma_transactions'
    )

    rule               = models.ForeignKey(
        ScoringRule, on_delete=models.PROTECT, related_name='transactions'
    )

    delta              = models.IntegerField()
    description        = models.TextField()
    snapshot_key       = models.CharField(max_length=512, blank=True)
    node_id            = models.CharField(max_length=128, db_index=True)
    detection_log      = models.ForeignKey(
        'detections.DetectionLog', null=True, blank=True, on_delete=models.SET_NULL
    )
    balance_after      = models.IntegerField(default=0)
    created_at         = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Karma Transaction'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['anonymous_identity', 'created_at']),
        ]

    def __str__(self):
        target = self.user.gamertag if self.user else str(self.anonymous_identity)
        sign = '+' if self.delta > 0 else ''
        return f"{target}: {sign}{self.delta} ({self.rule.action_key})"


class AdminKarmaOverride(models.Model):
    """
    Manual karma adjustment by SuperAdmin. Always logged for accountability.
    """
    admin            = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='overrides_given'
    )
    target_user      = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='overrides_received'
    )
    target_anonymous = models.ForeignKey(
        'identity.AnonymousIdentity', null=True, blank=True,
        on_delete=models.SET_NULL
    )
    delta            = models.IntegerField()
    reason           = models.TextField()
    old_total        = models.IntegerField()
    new_total        = models.IntegerField()
    created_at       = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Admin Karma Override'
        ordering = ['-created_at']

    def __str__(self):
        target = self.target_user.gamertag if self.target_user else str(self.target_anonymous)
        sign = '+' if self.delta > 0 else ''
        return f"Override {sign}{self.delta} on {target} by {self.admin.gamertag}"
