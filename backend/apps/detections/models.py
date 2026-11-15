from django.db import models
from django.utils import timezone

class DetectionLog(models.Model):
    ACTION_CHOICES = (
        ('standing', 'Standing'),
        ('walking', 'Walking'),
        ('running', 'Running'),
        ('fighting', 'Fighting'),
        ('sitting', 'Sitting'),
        ('unknown', 'Unknown'),
    )

    node_id = models.CharField(max_length=128, db_index=True)
    stream_id = models.IntegerField(default=0, db_index=True)
    label = models.CharField(max_length=64, default="person", db_index=True)
    action = models.CharField(max_length=64, choices=ACTION_CHOICES, default="unknown", db_index=True)
    confidence = models.FloatField(default=0.0)
    track_id = models.IntegerField(default=-1)
    box = models.JSONField(default=list, help_text="[x1, y1, x2, y2]")
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['node_id', 'stream_id', 'timestamp']),
            models.Index(fields=['action', 'timestamp']),
        ]

    def __str__(self):
        return f"[{self.node_id}:S{self.stream_id}] Track {self.track_id}: {self.label} ({self.action})"
