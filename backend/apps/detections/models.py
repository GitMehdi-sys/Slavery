from django.conf import settings
from django.db import models
from django.utils import timezone
import uuid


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
        ('removing_item', 'Removing Item (Review Only)'),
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
    event_id            = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    event_start          = models.DateTimeField(null=True, blank=True, db_index=True)
    event_end            = models.DateTimeField(null=True, blank=True)
    object_tracks        = models.JSONField(default=list, blank=True, help_text='Tracked people and relevant objects across the event')
    temporal_model       = models.CharField(max_length=128, blank=True)
    evidence_clip_key    = models.CharField(max_length=512, blank=True)
    zone                 = models.ForeignKey('policies.PlaceZone', null=True, blank=True, on_delete=models.SET_NULL, related_name='detections')
    policy               = models.ForeignKey('policies.ConductPolicy', null=True, blank=True, on_delete=models.SET_NULL, related_name='detections')
    policy_evaluation    = models.JSONField(default=dict, blank=True)
    review_status        = models.CharField(max_length=16, default='pending', choices=(
        ('pending', 'Pending review'), ('approved', 'Approved'), ('rejected', 'Rejected'),
    ), db_index=True)
    reviewed_by          = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='reviewed_detections'
    )
    reviewed_at          = models.DateTimeField(null=True, blank=True)
    review_reason        = models.TextField(blank=True)

    class Meta:
        verbose_name = 'Detection Log'
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['node_id', 'stream_id', 'timestamp']),
            models.Index(fields=['action', 'timestamp']),
            models.Index(fields=['resolved_user', 'timestamp']),
            models.Index(fields=['review_status', 'timestamp'], name='det_review_ts_idx'),
        ]

    def __str__(self):
        identity = self.resolved_user or self.resolved_anonymous or 'Unresolved'
        return f"[{self.node_id}:S{self.stream_id}] Track {self.track_id}: {self.action} -> {identity}"


class DetectionAppeal(models.Model):
    STATUS_CHOICES = [('pending', 'Pending'), ('upheld', 'Upheld'), ('reversed', 'Reversed')]
    detection = models.ForeignKey(DetectionLog, on_delete=models.PROTECT, related_name='appeals')
    appellant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='detection_appeals')
    reason = models.TextField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='pending', db_index=True)
    resolution = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='resolved_detection_appeals')
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)


class DetectionAuditEvent(models.Model):
    detection = models.ForeignKey(DetectionLog, on_delete=models.PROTECT, related_name='audit_events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    event_type = models.CharField(max_length=32)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['created_at', 'id']
