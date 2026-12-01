from django.db import models
from django.utils import timezone


class EdgeNode(models.Model):
    STATUS_CHOICES = (
        ('online', 'Online'),
        ('offline', 'Offline'),
    )

    node_id        = models.CharField(max_length=128, unique=True, db_index=True, help_text="Unique Edge Node Identifier")
    hostname       = models.CharField(max_length=256, default="unknown")
    cpu_cores      = models.IntegerField(default=0)
    physical_cores = models.IntegerField(default=0)
    ram_gb         = models.FloatField(default=0.0)
    max_streams    = models.IntegerField(default=4)
    platform       = models.CharField(max_length=64, default="unknown")
    status         = models.CharField(max_length=16, choices=STATUS_CHOICES, default='online', db_index=True)
    is_active      = models.BooleanField(default=True, db_index=True)
    cpu_pct        = models.FloatField(default=0.0)
    ram_pct        = models.FloatField(default=0.0)
    stream_count   = models.IntegerField(default=0)
    avg_fps        = models.FloatField(default=0.0)
    last_seen      = models.DateTimeField(default=timezone.now)
    registered_at  = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-last_seen']
        verbose_name = "Edge Node"
        verbose_name_plural = "Edge Nodes"

    def __str__(self):
        return f"{self.node_id} ({self.status}) - {self.hostname}"
