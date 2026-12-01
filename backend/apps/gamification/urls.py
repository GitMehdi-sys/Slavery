from django.urls import path
from .views import AchievementsListView, MyAchievementsView

urlpatterns = [
    path('', AchievementsListView.as_view(), name='achievements-list'),
    path('mine/', MyAchievementsView.as_view(), name='achievements-mine'),
]
