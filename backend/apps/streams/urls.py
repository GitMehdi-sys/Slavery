from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    StreamViewSet,
    AddStreamView,
    RemoveStreamView,
    AssignStreamView,
    StreamFeedTokenView,
    mjpeg_feed_view,
)

router = DefaultRouter()
router.register(r'pool', StreamViewSet, basename='stream')

urlpatterns = [
    path('add/', AddStreamView.as_view(), name='stream-add'),
    path('remove/', RemoveStreamView.as_view(), name='stream-remove'),
    path('assign/', AssignStreamView.as_view(), name='stream-assign'),
    path('<str:node_id>/<int:stream_id>/feed-token/', StreamFeedTokenView.as_view(), name='stream-feed-token'),
    path('<str:node_id>/<int:stream_id>/mjpeg/', mjpeg_feed_view, name='stream-mjpeg'),
    path('', include(router.urls)),
]
