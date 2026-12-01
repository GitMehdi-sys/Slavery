from django.contrib.auth.models import AbstractUser
from django.db import models


class UserProfile(AbstractUser):
    """
    Custom user model. Extends Django AbstractUser.
    AUTH_USER_MODEL must be set to 'users.UserProfile' in settings.
    """
    LEVEL_CHOICES = [
        ('citizen',      'Citizen'),
        ('guardian',     'Guardian'),
        ('paragon',      'Paragon'),
        ('delinquent',   'Delinquent'),
        ('troublemaker', 'Troublemaker'),
        ('outlaw',       'Outlaw'),
    ]

    gamertag         = models.CharField(max_length=64, unique=True)
    bio              = models.TextField(blank=True)
    avatar_url       = models.URLField(blank=True)

    # Biometric face enrollment (no raw face images stored; 512-d embeddings only)
    face_enrolled    = models.BooleanField(default=False)
    face_embedding   = models.JSONField(null=True, blank=True)

    # Karma / game state
    total_karma      = models.IntegerField(default=0, db_index=True)
    karma_rank       = models.IntegerField(null=True, blank=True, db_index=True)
    level            = models.CharField(max_length=32, choices=LEVEL_CHOICES, default='citizen')
    streak_days      = models.IntegerField(default=0)
    last_active_date = models.DateField(null=True, blank=True)

    # Push notifications (Firebase Cloud Messaging)
    fcm_token        = models.CharField(max_length=512, blank=True)

    # SuperAdmin flag + optional TOTP secret for 2FA
    is_superadmin    = models.BooleanField(default=False)
    totp_secret      = models.CharField(max_length=64, blank=True)

    # Timestamps
    created_at       = models.DateTimeField(auto_now_add=True)
    updated_at       = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'User Profile'
        verbose_name_plural = 'User Profiles'
        ordering = ['-total_karma']

    def __str__(self):
        return f"{self.gamertag} ({self.total_karma} karma)"

    def compute_level(self):
        """Recompute level based on total_karma. Call after every transaction."""
        if self.total_karma >= 500:
            self.level = 'paragon'
        elif self.total_karma >= 100:
            self.level = 'guardian'
        elif self.total_karma >= 0:
            self.level = 'citizen'
        elif self.total_karma >= -50:
            self.level = 'delinquent'
        elif self.total_karma >= -150:
            self.level = 'troublemaker'
        else:
            self.level = 'outlaw'
        return self.level
