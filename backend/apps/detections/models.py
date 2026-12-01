from django.conf import settings
from django.db import models
from django.utils import timezone


class DetectionLog(models.Model):
    """
    Raw detection event from edge camera node.
    Extended with face_embedding and resolved identity fields.
    """
    ACTION_CHOICES = (
        ('standing',     'Standing'),
        ('walking',      'Walking'),
        ('running',      'Running'),
        ('fighting',     'Fighting'),
        ('sitting',      'Sitting'),
        ('littering',    'Littering'),
        ('cleaning',     'Cleaning'),
        ('helping',      'Helping'),
        ('holding_door', 'Holding Door'),
        ('unknown',      'Unknown'),
    )

    node_id             = models.CharField(max_length=128, db_index=True)
    stream_id           = models.IntegerField(default=0, db_index=True)
    label               = models.CharField(max_length=64, default="person", db_index=True)
    action              = models.CharField(max_length=64, choices=ACTION_CHOICES, default="unknown", db_index=True)
    confidence          = models.FloatField(default=0.0)
    track_id            = models.IntegerField(default=-1)
    box                 = models.JSONField(default=list, help_text="[x1, y1, x2, y2]")

    # Face data (populated by edge agent)
    face_detected       = models.BooleanField(default=False)
    face_embedding      = models.JSONField(null=True, blank=True)

    # Resolved identity (populated by IdentityResolverService)
    resolved_user       = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='detections'
    )
    resolved_anonymous  = models.ForeignKey(
        'identity.AnonymousIdentity', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='detections'
    )
    identity_confidence = models.FloatField(default=0.0)

    timestamp           = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        verbose_name = 'Detection Log'
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['node_id', 'stream_id', 'timestamp']),
            models.Index(fields=['action', 'timestamp']),
            models.Index(fields=['resolved_user', 'timestamp']),
        ]

    def __str__(self):
        identity = self.resolved_user or self.resolved_anonymous or 'Unresolved'
        return f"[{self.node_id}:S{self.stream_id}] Track {self.track_id}: {self.action} -> {identity}"
