from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    EdgeNodeViewSet,
    RegisterNodeView,
    HeartbeatView,
    AssignmentView,
    BatchIngestView,
)

router = DefaultRouter()
router.register(r'nodes', EdgeNodeViewSet, basename='node')

urlpatterns = [
    path('register/', RegisterNodeView.as_view(), name='node-register'),
    path('heartbeat/', HeartbeatView.as_view(), name='node-heartbeat'),
    path('assignment/', AssignmentView.as_view(), name='node-assignment'),
    path('events/batch/', BatchIngestView.as_view(), name='node-events-batch'),
    path('', include(router.urls)),
]
