from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    AlertViewSet,
    LiveAlertsView,
    ClearAlertsView,
    MyAlertsView,
    MarkAlertReadView,
)

router = DefaultRouter()
router.register(r'history', AlertViewSet, basename='alert-history')

urlpatterns = [
    path('mine/', MyAlertsView.as_view(), name='alerts-mine'),
    path('<int:pk>/read/', MarkAlertReadView.as_view(), name='alerts-mark-read'),
    path('live/', LiveAlertsView.as_view(), name='alerts-live'),
    path('clear/', ClearAlertsView.as_view(), name='alerts-clear'),
    path('', include(router.urls)),
]
