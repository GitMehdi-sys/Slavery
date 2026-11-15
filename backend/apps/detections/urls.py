from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import DetectionLogViewSet, IngestFrameView, IngestDetectionsView

router = DefaultRouter()
router.register(r'history', DetectionLogViewSet, basename='detection-history')

urlpatterns = [
    path('frame/', IngestFrameView.as_view(), name='ingest-frame'),
    path('detections/', IngestDetectionsView.as_view(), name='ingest-detections'),
    path('', include(router.urls)),
]
