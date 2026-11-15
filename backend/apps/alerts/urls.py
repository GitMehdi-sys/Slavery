from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import AlertViewSet, LiveAlertsView, ClearAlertsView

router = DefaultRouter()
router.register(r'history', AlertViewSet, basename='alert-history')

urlpatterns = [
    path('live/', LiveAlertsView.as_view(), name='alerts-live'),
    path('clear/', ClearAlertsView.as_view(), name='alerts-clear'),
    path('', include(router.urls)),
]
