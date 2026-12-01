from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import Achievement, UserAchievement


class AchievementsListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        unlocked_map = {
            ua.achievement_id: ua.unlocked_at.isoformat()
            for ua in UserAchievement.objects.filter(user=request.user)
        }
        items = []
        for ach in Achievement.objects.filter(is_active=True):
            items.append({
                'id': str(ach.id),
                'code': ach.code,
                'title': ach.title,
                'description': ach.description,
                'badgeIconUrl': ach.badge_icon_url,
                'criteria': ach.criteria_json,
                'unlockedAt': unlocked_map.get(ach.id),
            })
        return Response(items)


class MyAchievementsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        uas = UserAchievement.objects.filter(user=request.user).select_related('achievement')
        return Response([
            {
                'id': str(ua.achievement.id),
                'code': ua.achievement.code,
                'title': ua.achievement.title,
                'description': ua.achievement.description,
                'badgeIconUrl': ua.achievement.badge_icon_url,
                'unlockedAt': ua.unlocked_at.isoformat(),
            }
            for ua in uas
        ])
