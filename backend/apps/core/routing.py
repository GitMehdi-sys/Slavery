from django.urls import path, re_path
from apps.nodes.consumers import DashboardConsumer

websocket_urlpatterns = [
    re_path(r'^ws/dashboard/?$', DashboardConsumer.as_asgi()),
]
