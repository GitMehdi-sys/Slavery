from django.conf import settings
from django.db import models


class Achievement(models.Model):
    """
    Definition of an unlockable achievement/badge.
    """
    code           = models.CharField(max_length=64, unique=True)
    title          = models.CharField(max_length=128)
    description    = models.TextField()
    badge_icon_url = models.URLField(blank=True)
    criteria_json  = models.JSONField(default=dict)
    is_active      = models.BooleanField(default=True)
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Achievement'
        ordering = ['code']

    def __str__(self):
        return f"{self.title} ({self.code})"


class UserAchievement(models.Model):
    """
    Record of an achievement unlocked by a specific user.
    """
    user        = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='achievements'
    )
    achievement = models.ForeignKey(
        Achievement, on_delete=models.CASCADE, related_name='earned_by'
    )
    unlocked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'achievement')
        verbose_name = 'User Achievement'
        ordering = ['-unlocked_at']

    def __str__(self):
        return f"{self.user.gamertag} unlocked {self.achievement.code}"
