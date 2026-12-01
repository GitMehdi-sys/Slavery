import json
from channels.generic.websocket import AsyncWebsocketConsumer
from consumers.auth import authenticate_ws_user


class UserFeedConsumer(AsyncWebsocketConsumer):
    """
    Authenticated user WebSocket. JWT token validated in query string (?token=...).
    Clients join group "user_{user_id}" and "all_users" and receive:
    - KARMA_AWARDED: score change with description
    - ACHIEVEMENT_UNLOCKED: badge earned
    - ALERT_RECEIVED: admin-targeted or broadcast notification
    Path: /ws/user/
    """

    async def connect(self):
        self.user = await authenticate_ws_user(self.scope.get('query_string', b''))
        if self.user is None:
            await self.close(code=4001)
            return

        self.user_group = f"user_{self.user.id}"
        self.broadcast_group = "all_users"
        await self.channel_layer.group_add(self.user_group, self.channel_name)
        await self.channel_layer.group_add(self.broadcast_group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, 'user_group'):
            await self.channel_layer.group_discard(self.user_group, self.channel_name)
        if hasattr(self, 'broadcast_group'):
            await self.channel_layer.group_discard(self.broadcast_group, self.channel_name)

    async def karma_awarded(self, event):
        await self.send(text_data=json.dumps(event['payload']))

    async def achievement_unlocked(self, event):
        await self.send(text_data=json.dumps(event['payload']))

    async def alert_received(self, event):
        await self.send(text_data=json.dumps(event['payload']))
