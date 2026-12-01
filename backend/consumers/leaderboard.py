import json
from channels.generic.websocket import AsyncWebsocketConsumer


class LeaderboardConsumer(AsyncWebsocketConsumer):
    """
    Public WebSocket consumer. No authentication required.
    Clients join group "leaderboard" and receive:
    - LEADERBOARD_UPDATE: full top-N list refresh
    - KARMA_TICKER: individual karma event for the activity feed
    Path: /ws/leaderboard/
    """
    GROUP_NAME = 'leaderboard'

    async def connect(self):
        await self.channel_layer.group_add(self.GROUP_NAME, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.GROUP_NAME, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        if text_data:
            try:
                data = json.loads(text_data)
                if data.get('action') == 'ping':
                    await self.send(text_data=json.dumps({'event': 'PONG', 'data': {}}))
            except Exception:
                pass

    async def leaderboard_update(self, event):
        await self.send(text_data=json.dumps(event['payload']))

    async def karma_ticker(self, event):
        await self.send(text_data=json.dumps(event['payload']))
