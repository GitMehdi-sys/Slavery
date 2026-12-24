from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import DetectionAppealQueueView, DetectionAppealResolutionView, DetectionAppealView, DetectionAuditHistoryView, DetectionLogViewSet, DetectionReviewQueueView, DetectionReviewView, IngestFrameView, IngestDetectionsView
from .upload import UploadDetectionTestView

router = DefaultRouter()
router.register(r'history', DetectionLogViewSet, basename='detection-history')

urlpatterns = [
    path('review-queue/', DetectionReviewQueueView.as_view(), name='detection-review-queue'),
    path('appeals/review-queue/', DetectionAppealQueueView.as_view(), name='detection-appeal-review-queue'),
    path('<int:pk>/review/', DetectionReviewView.as_view(), name='detection-review'),
    path('<int:pk>/audit/', DetectionAuditHistoryView.as_view(), name='detection-audit'),
    path('<int:pk>/appeal/', DetectionAppealView.as_view(), name='detection-appeal'),
    path('appeals/<int:pk>/resolve/', DetectionAppealResolutionView.as_view(), name='detection-appeal-resolve'),
    path('frame/', IngestFrameView.as_view(), name='ingest-frame'),
    path('detections/', IngestDetectionsView.as_view(), name='ingest-detections'),
    path('test-upload/', UploadDetectionTestView.as_view(), name='test-upload-detection'),
    path('', include(router.urls)),
]
