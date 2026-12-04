import hashlib
import hmac
import time

from django.conf import settings
from rest_framework.permissions import BasePermission


class IsSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, 'is_superadmin', False))


class SignedNodeRequest(BasePermission):
    """Shared-secret HMAC for edge requests; signs timestamp, method, path and raw body."""
    message = 'Valid X-Node-Timestamp and X-Node-Signature headers are required.'

    def has_permission(self, request, view):
        secret = str(getattr(settings, 'NODE_HMAC_SECRET', '')).encode()
        if not secret:
            return False
        raw_timestamp = request.headers.get('X-Node-Timestamp', '')
        signature = request.headers.get('X-Node-Signature', '')
        try:
            timestamp = int(raw_timestamp)
        except (TypeError, ValueError):
            return False
        if abs(int(time.time()) - timestamp) > 60:
            return False
        message = b'\n'.join([
            raw_timestamp.encode(), request.method.upper().encode(), request.get_full_path().encode(), request.body,
        ])
        expected = hmac.new(secret, message, hashlib.sha256).hexdigest()
        return bool(signature and hmac.compare_digest(signature, expected))


class FeedStreamPermission(BasePermission):
    """JWT-authenticated API or short-lived signed token for native img clients."""
    def has_permission(self, request, view):
        if request.user and request.user.is_authenticated:
            return True
        from django.core import signing
        node_id = view.kwargs.get('node_id')
        stream_id = int(view.kwargs.get('stream_id', -1))
        token = request.query_params.get('token', '')
        try:
            payload = signing.loads(token, salt='stream-feed', max_age=60)
            return payload.get('node_id') == node_id and payload.get('stream_id') == stream_id
        except signing.BadSignature:
            return False
