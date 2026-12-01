import json
from urllib.parse import parse_qs
from channels.db import database_sync_to_async
from rest_framework_simplejwt.tokens import AccessToken
from apps.users.models import UserProfile


@database_sync_to_async
def authenticate_ws_user(query_string: bytes):
    """Validate JWT access token from WebSocket query string (?token=...)."""
    try:
        params = parse_qs(query_string.decode('utf-8'))
        token_list = params.get('token', [])
        if not token_list:
            return None
        token = AccessToken(token_list[0])
        user_id = token.get('user_id')
        if not user_id:
            return None
        return UserProfile.objects.filter(id=user_id, is_active=True).first()
    except Exception:
        return None
