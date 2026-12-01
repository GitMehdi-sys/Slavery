from django.urls import path
from .views import EnrollFaceView, ClaimPreviewView, ClaimConfirmView

urlpatterns = [
    path('enroll-face/', EnrollFaceView.as_view(), name='identity-enroll-face'),
    path('claim/preview/', ClaimPreviewView.as_view(), name='identity-claim-preview'),
    path('claim/confirm/', ClaimConfirmView.as_view(), name='identity-claim-confirm'),
]
