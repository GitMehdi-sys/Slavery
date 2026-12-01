from rest_framework import serializers
from .models import Achievement, UserAchievement


class AchievementSerializer(serializers.ModelSerializer):
    badgeIconUrl = serializers.URLField(source='badge_icon_url')

    class Meta:
        model = Achievement
        fields = ['id', 'code', 'title', 'description', 'badgeIconUrl', 'criteria_json']
