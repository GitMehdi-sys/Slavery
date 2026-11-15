from django.db import models
from django.utils import timezone

class AlertLog(models.Model):
    LEVEL_CHOICES = (
        ('info', 'Info'),
        ('warning', 'Warning'),
        ('critical', 'Critical'),
    )

    CATEGORY_CHOICES = (
        ('node_health', 'Node Health'),
        ('stream_health', 'Stream Health'),
        ('performance', 'Performance'),
        ('summary', 'Summary'),
    )

    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, db_index=True)
    level = models.CharField(max_length=16, choices=LEVEL_CHOICES, db_index=True)
    title = models.CharField(max_length=256)
    message = models.TextField()
    node_id = models.CharField(max_length=128, null=True, blank=True, db_index=True)
    stream_id = models.IntegerField(null=True, blank=True)
    suggestion = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.level.upper()}] {self.title} ({self.created_at.strftime('%H:%M:%S')})"
