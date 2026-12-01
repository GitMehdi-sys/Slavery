import json
from channels.generic.websocket import AsyncWebsocketConsumer
from consumers.auth import authenticate_ws_user


class AdminCockpitConsumer(AsyncWebsocketConsumer):
    """
    SuperAdmin-only WebSocket. Requires is_superadmin=True on user.
    Joins group "admin_cockpit" and receives:
    - NODE_HEALTH: live edge node stats (CPU, RAM, FPS)
    - LIVE_DETECTION: every incoming detection event summary
    - ANOMALY_FLAG: unusual scoring spike or spoofing attempt detected
    - ALERT_ECHO: confirmation when an alert is dispatched
    Path: /ws/admin/live/
    """
    GROUP_NAME = 'admin_cockpit'

    async def connect(self):
        self.user = await authenticate_ws_user(self.scope.get('query_string', b''))
        if self.user is None:
            await self.close(code=4001)
            return
        if not getattr(self.user, 'is_superadmin', False):
            await self.close(code=4003)
            return

        await self.channel_layer.group_add(self.GROUP_NAME, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.GROUP_NAME, self.channel_name)

    async def node_health(self, event):
        await self.send(text_data=json.dumps(event['payload']))

    async def live_detection(self, event):
        await self.send(text_data=json.dumps(event['payload']))

    async def anomaly_flag(self, event):
        await self.send(text_data=json.dumps(event['payload']))

    async def alert_echo(self, event):
        await self.send(text_data=json.dumps(event['payload']))
