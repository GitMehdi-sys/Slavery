"""
Root URL Configuration for SLAVERY Gamified Karma CCTV Central Server.
Supports modern versioned API (/api/v1/) and edge agent legacy routes.
"""

from django.contrib import admin
from django.urls import path, include
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

from apps.core.views import StatsView, RootInfoView, dashboard_html_view
from apps.nodes.views import RegisterNodeView, HeartbeatView, AssignmentView, EdgeNodeViewSet
from apps.streams.views import AddStreamView, RemoveStreamView, AssignStreamView, mjpeg_feed_view
from apps.detections.views import IngestFrameView, IngestDetectionsView
from apps.alerts.views import LiveAlertsView, ClearAlertsView

api_v1_patterns = [
    path('auth/', include('apps.users.urls')),
    path('identity/', include('apps.identity.urls')),
    path('karma/', include('apps.karma.urls')),
    path('achievements/', include('apps.gamification.urls')),
    path('admin/', include('apps.karma.admin_urls')),
    path('nodes/', include('apps.nodes.urls')),
    path('streams/', include('apps.streams.urls')),
    path('detections/', include('apps.detections.urls')),
    path('policies/', include('apps.policies.urls')),
    path('alerts/', include('apps.alerts.urls')),
    path('stats/', StatsView.as_view(), name='api-stats'),
    path('', RootInfoView.as_view(), name='api-root'),
]

urlpatterns = [
    path('admin/', admin.site.urls),

    # OpenAPI Schema & Documentation
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),

    # Versioned API
    path('api/v1/', include((api_v1_patterns, 'v1'))),

    # Legacy Edge Agent Routes
    path('register', RegisterNodeView.as_view(), name='legacy-register'),
    path('register/', RegisterNodeView.as_view()),
    path('heartbeat', HeartbeatView.as_view(), name='legacy-heartbeat'),
    path('heartbeat/', HeartbeatView.as_view()),
    path('assignment', AssignmentView.as_view(), name='legacy-assignment'),
    path('assignment/', AssignmentView.as_view()),
    path('ingest/frame', IngestFrameView.as_view(), name='legacy-ingest-frame'),
    path('ingest/frame/', IngestFrameView.as_view()),
    path('ingest/detections', IngestDetectionsView.as_view(), name='legacy-ingest-detections'),
    path('ingest/detections/', IngestDetectionsView.as_view()),
    path('streams/add', AddStreamView.as_view(), name='legacy-stream-add'),
    path('streams/add/', AddStreamView.as_view()),
    path('streams/remove', RemoveStreamView.as_view(), name='legacy-stream-remove'),
    path('streams/remove/', RemoveStreamView.as_view()),
    path('streams/assign', AssignStreamView.as_view(), name='legacy-stream-assign'),
    path('streams/assign/', AssignStreamView.as_view()),
    path('streams/<str:node_id>/<int:stream_id>/mjpeg', mjpeg_feed_view, name='legacy-stream-mjpeg'),
    path('streams/<str:node_id>/<int:stream_id>/mjpeg/', mjpeg_feed_view),
    path('nodes', EdgeNodeViewSet.as_view({'get': 'list'}), name='legacy-nodes'),
    path('nodes/', EdgeNodeViewSet.as_view({'get': 'list'})),
    path('stats', StatsView.as_view(), name='legacy-stats'),
    path('stats/', StatsView.as_view()),
    path('alerts', LiveAlertsView.as_view(), name='legacy-alerts'),
    path('alerts/', LiveAlertsView.as_view()),
    path('alerts/clear', ClearAlertsView.as_view(), name='legacy-alerts-clear'),
    path('alerts/clear/', ClearAlertsView.as_view()),
    path('dashboard', dashboard_html_view, name='legacy-dashboard'),
    path('dashboard/', dashboard_html_view),
    path('', RootInfoView.as_view(), name='root-discovery'),
]
