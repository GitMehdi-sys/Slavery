from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(UserAdmin):
    list_display = (
        'username', 'gamertag', 'email', 'total_karma',
        'karma_rank', 'level', 'face_enrolled', 'is_superadmin',
    )
    list_filter = ('level', 'face_enrolled', 'is_superadmin', 'is_staff')
    search_fields = ('username', 'gamertag', 'email')
    ordering = ('-total_karma',)
    fieldsets = UserAdmin.fieldsets + (
        ('Karma & Gamification', {
            'fields': (
                'gamertag', 'bio', 'avatar_url',
                'total_karma', 'karma_rank', 'level',
                'streak_days', 'last_active_date',
            ),
        }),
        ('Biometrics & Security', {
            'fields': ('face_enrolled', 'fcm_token', 'is_superadmin', 'totp_secret'),
        }),
    )
