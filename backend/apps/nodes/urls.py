from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    EdgeNodeViewSet,
    RegisterNodeView,
    HeartbeatView,
    AssignmentView,
    BatchIngestView,
    IngestEvidenceView,
)

router = DefaultRouter()
router.register(r'', EdgeNodeViewSet, basename='node')

urlpatterns = [
    path('register/', RegisterNodeView.as_view(), name='node-register'),
    path('heartbeat/', HeartbeatView.as_view(), name='node-heartbeat'),
    path('assignment/', AssignmentView.as_view(), name='node-assignment'),
    path('events/batch/', BatchIngestView.as_view(), name='node-events-batch'),
    path('<str:node_id>/evidence/', IngestEvidenceView.as_view(), name='node-evidence-ingest'),
    path('', include(router.urls)),
]
