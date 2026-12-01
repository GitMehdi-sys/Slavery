from django.urls import path, re_path
from apps.nodes.consumers import DashboardConsumer
from consumers.leaderboard import LeaderboardConsumer
from consumers.user_feed import UserFeedConsumer
from consumers.admin_cockpit import AdminCockpitConsumer

websocket_urlpatterns = [
    re_path(r'^ws/dashboard/?$', DashboardConsumer.as_asgi()),
    path('ws/leaderboard/', LeaderboardConsumer.as_asgi()),
    path('ws/user/', UserFeedConsumer.as_asgi()),
    path('ws/admin/live/', AdminCockpitConsumer.as_asgi()),
]
