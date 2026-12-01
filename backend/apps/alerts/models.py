from django.conf import settings
from django.db import models
from django.utils import timezone


class AlertLog(models.Model):
    """
    System and SuperAdmin-issued alerts. Targets can be a specific user, all users,
    or a filtered segment. Also covers node/stream health system alerts.
    """
    LEVEL_CHOICES = [
        ('info',     'Info'),
        ('warning',  'Warning'),
        ('critical', 'Critical'),
    ]

    CATEGORY_CHOICES = [
        ('node_health',     'Node Health'),
        ('stream_health',   'Stream Health'),
        ('performance',     'Performance'),
        ('karma_event',     'Karma Event'),
        ('achievement',     'Achievement'),
        ('admin_broadcast', 'Admin Broadcast'),
        ('admin_targeted',  'Admin Targeted'),
        ('summary',         'Summary'),
    ]

    category      = models.CharField(max_length=32, choices=CATEGORY_CHOICES, db_index=True)
    level         = models.CharField(max_length=16, choices=LEVEL_CHOICES, db_index=True)
    title         = models.CharField(max_length=256)
    message       = models.TextField()

    # System context (node/stream health alerts)
    node_id       = models.CharField(max_length=128, null=True, blank=True, db_index=True)
    stream_id     = models.IntegerField(null=True, blank=True)
    suggestion    = models.TextField(null=True, blank=True)

    # User targeting (admin-issued alerts)
    target_user   = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='received_alerts'
    )
    is_broadcast  = models.BooleanField(default=False)

    # Delivery tracking
    is_push_sent  = models.BooleanField(default=False)
    is_read       = models.BooleanField(default=False)

    # Attribution
    sent_by_admin = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='sent_alerts'
    )

    created_at    = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        verbose_name = 'Alert Log'
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.level.upper()}] {self.title} ({self.created_at.strftime('%H:%M:%S')})"


class AuditLog(models.Model):
    """
    Append-only immutable log of all SuperAdmin actions.
    Never update or delete rows from this table.
    """
    admin              = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='audit_actions'
    )
    action_type        = models.CharField(max_length=64, db_index=True)
    target_description = models.CharField(max_length=256)
    old_value          = models.JSONField(null=True, blank=True)
    new_value          = models.JSONField(null=True, blank=True)
    reason             = models.TextField()
    ip_address         = models.GenericIPAddressField(null=True, blank=True)
    created_at         = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Audit Log'
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.action_type}] by {self.admin.gamertag} at {self.created_at}"
