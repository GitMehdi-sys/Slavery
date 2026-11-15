from django.db import models
from apps.nodes.models import EdgeNode

class Stream(models.Model):
    url = models.CharField(max_length=512, unique=True, db_index=True, help_text="RTSP URL or video file path")
    assigned_node = models.ForeignKey(
        EdgeNode, null=True, blank=True, on_delete=models.SET_NULL, related_name='streams'
    )
    name = models.CharField(max_length=256, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.name:
            self.name = self.url.replace('\\', '/').rstrip('/').split('/')[-1] or self.url
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} -> {self.assigned_node_id or 'unassigned'}"


class StreamStats(models.Model):
    stream = models.OneToOneField(Stream, on_delete=models.CASCADE, related_name='stats')
    node = models.ForeignKey(EdgeNode, on_delete=models.CASCADE, related_name='stream_stats')
    stream_index = models.IntegerField(default=0, help_text="Pipeline/slot index on edge node")
    fps = models.FloatField(default=0.0)
    model_ms = models.FloatField(default=0.0)
    e2e_ms = models.FloatField(default=0.0)
    last_frame_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Stream stats"

    def __str__(self):
        return f"{self.stream.name} ({self.fps:.1f} FPS, {self.model_ms:.1f}ms)"
