import datetime
from django.conf import settings
from django.db import models
from django.utils import timezone


class AnonymousIdentity(models.Model):
    """
    Represents a person detected by cameras who has NOT yet registered.
    Stores their face embedding centroid so their history is preserved until sign-up.
    """
    CLAIM_STATUS_CHOICES = [
        ('unclaimed',      'Unclaimed'),
        ('pending_review', 'Pending Admin Review'),
        ('claimed',        'Claimed'),
    ]

    alias                    = models.CharField(max_length=32, unique=True, db_index=True)
    centroid_embedding       = models.JSONField()
    sample_face_url          = models.URLField(blank=True)
    total_karma              = models.IntegerField(default=0, db_index=True)

    # Claiming lifecycle
    is_claimed               = models.BooleanField(default=False, db_index=True)
    claim_status             = models.CharField(
        max_length=24, choices=CLAIM_STATUS_CHOICES, default='unclaimed', db_index=True
    )
    pending_claim_user       = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='pending_identity_claims'
    )
    pending_claim_confidence = models.FloatField(null=True, blank=True)
    claimed_by               = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='claimed_identity'
    )
    claimed_at               = models.DateTimeField(null=True, blank=True)

    # Detection metadata
    first_seen               = models.DateTimeField(auto_now_add=True)
    last_seen                = models.DateTimeField(default=timezone.now)
    detection_count          = models.IntegerField(default=0)

    # Privacy TTL: unclaimed identities auto-purge after this date
    expires_at               = models.DateTimeField()

    class Meta:
        verbose_name = 'Anonymous Identity'
        verbose_name_plural = 'Anonymous Identities'
        ordering = ['-last_seen']
        indexes = [
            models.Index(fields=['is_claimed', 'expires_at']),
        ]

    def save(self, *args, **kwargs):
        if not self.expires_at:
            ttl_days = getattr(settings, 'KARMA_CONFIG', {}).get('ANONYMOUS_TTL_DAYS', 60)
            self.expires_at = timezone.now() + datetime.timedelta(days=ttl_days)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.alias} ({'claimed' if self.is_claimed else self.claim_status}, {self.total_karma} karma)"


class FaceEmbeddingSample(models.Model):
    """
    Individual face embedding observation for an anonymous identity.
    Used to refine the centroid embedding over time.
    """
    identity         = models.ForeignKey(
        AnonymousIdentity, on_delete=models.CASCADE, related_name='samples'
    )
    embedding        = models.JSONField()
    node_id          = models.CharField(max_length=128)
    captured_at      = models.DateTimeField(auto_now_add=True)
    similarity_score = models.FloatField(default=0.0)

    class Meta:
        ordering = ['-captured_at']

    def __str__(self):
        return f"Sample for {self.identity.alias} @ {self.node_id} (sim={self.similarity_score:.2f})"
