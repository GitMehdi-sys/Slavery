import json
import time
from channels.generic.websocket import AsyncWebsocketConsumer
from apps.core import state
from consumers.auth import authenticate_ws_user

class DashboardConsumer(AsyncWebsocketConsumer):
    """
    WebSocket consumer for real-time dashboard data (Next.js & Flutter).
    Subscribes to 'dashboard' group for alerts and periodic stats broadcasts.
    """
    async def connect(self):
        self.user = await authenticate_ws_user(self.scope.get('query_string', b''))
        if self.user is None:
            await self.close(code=4001)
            return
        self.room_group_name = "dashboard"
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()

        # Send initial state immediately on connection
        await self.send(text_data=json.dumps({
            "type": "initial_state",
            "nodes": list(state.nodes.values()),
            "stream_pool": state.stream_pool,
            "stream_stats": state.stream_stats,
            "alert_count": len(state.alerts),
            "server_time": time.time(),
        }))

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
            action = data.get("action")
            if action == "ping":
                await self.send(text_data=json.dumps({"type": "pong", "timestamp": time.time()}))
            elif action == "get_stats":
                await self.send(text_data=json.dumps({
                    "type": "stats_update",
                    "nodes": list(state.nodes.values()),
                    "stream_pool": state.stream_pool,
                    "stream_stats": state.stream_stats,
                    "latest_detections": state.latest_detections,
                    "server_time": time.time(),
                }))
        except Exception:
            pass

    async def alert_message(self, event):
        """Handler for 'alert_message' events forwarded from channel layer."""
        await self.send(text_data=json.dumps({
            "type": "new_alert",
            "alert": event["data"]
        }))

    async def stats_broadcast(self, event):
        """Handler for periodic stats broadcast."""
        await self.send(text_data=json.dumps({
            "type": "stats_broadcast",
            "data": event["data"]
        }))
