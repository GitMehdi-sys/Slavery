from django.urls import path
from .views import (
    LeaderboardView,
    PublicRulesView,
    MyKarmaHistoryView,
    MyStatsView,
    PublicProfileView,
    SnapshotSignedView,
)

urlpatterns = [
    path('leaderboard/', LeaderboardView.as_view(), name='karma-leaderboard'),
    path('rules/', PublicRulesView.as_view(), name='karma-public-rules'),
    path('my-history/', MyKarmaHistoryView.as_view(), name='karma-my-history'),
    path('my-stats/', MyStatsView.as_view(), name='karma-my-stats'),
    path('profile/<str:pk>/', PublicProfileView.as_view(), name='karma-public-profile'),
    path('snapshots/', SnapshotSignedView.as_view(), name='karma-snapshot-signed'),
]
