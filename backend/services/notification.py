import logging
import os
from typing import Optional
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings

log = logging.getLogger("slavery.notification")


class NotificationService:
    """
    Dispatches real-time notifications via Django Channels WebSocket groups
    and Firebase Cloud Messaging (FCM) push notifications.
    """

    _firebase_initialized = False

    def notify_karma_awarded(self, transaction):
        """
        Sends KARMA_AWARDED event to:
        - WebSocket group "user_{user_id}" (mobile app live feed)
        - FCM push if user.fcm_token is set
        - WebSocket group "leaderboard" (public dashboard score ticker)
        """
        from services.storage import get_signed_snapshot_url

        tx_payload = {
            "id": str(transaction.id),
            "delta": transaction.delta,
            "balanceAfter": transaction.balance_after,
            "actionKey": transaction.rule.action_key,
            "actionTitle": transaction.rule.label,
            "description": transaction.description,
            "nodeId": transaction.node_id,
            "snapshotSignedUrl": get_signed_snapshot_url(transaction.snapshot_key),
            "timestamp": transaction.created_at.isoformat(),
        }

        if transaction.user_id:
            user = transaction.user
            self._send_ws(f"user_{user.id}", "karma_awarded", {
                "event": "KARMA_AWARDED",
                "data": tx_payload,
            })
            if user.fcm_token:
                sign = "+" if transaction.delta > 0 else ""
                self._send_fcm(
                    user.fcm_token,
                    title=f"Karma {sign}{transaction.delta}: {transaction.rule.label}",
                    body=transaction.description,
                    data={"type": "KARMA_AWARDED", "transaction_id": str(transaction.id)},
                )
            identity_summary = {
                "id": f"user_{user.id}",
                "isRegistered": True,
                "displayName": user.gamertag,
                "avatarUrl": user.avatar_url or None,
                "totalKarma": user.total_karma,
                "rank": user.karma_rank or 0,
                "tier": user.level,
                "achievementCount": user.achievements.count(),
                "streakDays": user.streak_days,
            }
        elif transaction.anonymous_identity_id:
            anon = transaction.anonymous_identity
            identity_summary = {
                "id": f"anon_{anon.id}",
                "isRegistered": False,
                "displayName": anon.alias,
                "avatarUrl": None,
                "totalKarma": anon.total_karma,
                "rank": 0,
                "tier": "citizen" if anon.total_karma >= 0 else "delinquent",
                "achievementCount": 0,
                "streakDays": 0,
            }
        else:
            return

        self._send_ws("leaderboard", "karma_ticker", {
            "event": "KARMA_TICKER",
            "data": {
                "identity": identity_summary,
                "delta": transaction.delta,
                "description": transaction.description,
                "timestamp": transaction.created_at.isoformat(),
            },
        })

    def notify_achievement_unlocked(self, user_achievement):
        """Sends ACHIEVEMENT_UNLOCKED to user WebSocket + FCM."""
        user = user_achievement.user
        ach = user_achievement.achievement
        payload = {
            "id": str(ach.id),
            "code": ach.code,
            "title": ach.title,
            "description": ach.description,
            "badgeIconUrl": ach.badge_icon_url,
            "unlockedAt": user_achievement.unlocked_at.isoformat(),
        }
        self._send_ws(f"user_{user.id}", "achievement_unlocked", {
            "event": "ACHIEVEMENT_UNLOCKED",
            "data": payload,
        })
        if user.fcm_token:
            self._send_fcm(
                user.fcm_token,
                title=f"Achievement Unlocked: {ach.title}",
                body=ach.description,
                data={"type": "ACHIEVEMENT_UNLOCKED", "code": ach.code},
            )

    def notify_alert(self, alert, send_push: bool = True):
        """
        Routes admin-issued alerts:
        - is_broadcast=True -> WebSocket group "all_users" + FCM to all tokens
        - target_user set -> WebSocket group "user_{id}" + FCM to that token
        """
        from apps.users.models import UserProfile

        payload = {
            "id": str(alert.id),
            "level": alert.level,
            "category": alert.category,
            "title": alert.title,
            "message": alert.message,
            "isRead": alert.is_read,
            "createdAt": alert.created_at.isoformat(),
        }

        if alert.is_broadcast:
            self._send_ws("all_users", "alert_received", {
                "event": "ALERT_RECEIVED",
                "data": payload,
            })
            if send_push:
                tokens = UserProfile.objects.exclude(fcm_token='').values_list('fcm_token', flat=True)
                for tok in tokens:
                    self._send_fcm(tok, alert.title, alert.message, {"alert_id": str(alert.id)})
                alert.is_push_sent = True
                alert.save(update_fields=['is_push_sent'])
        elif alert.target_user_id:
            self._send_ws(f"user_{alert.target_user_id}", "alert_received", {
                "event": "ALERT_RECEIVED",
                "data": payload,
            })
            if send_push and alert.target_user and alert.target_user.fcm_token:
                self._send_fcm(
                    alert.target_user.fcm_token,
                    alert.title,
                    alert.message,
                    {"alert_id": str(alert.id)},
                )
                alert.is_push_sent = True
                alert.save(update_fields=['is_push_sent'])

        self._send_ws("admin_cockpit", "alert_echo", {
            "event": "ALERT_ECHO",
            "data": payload,
        })

    def push_leaderboard_update(self, top_n: list):
        """Sends LEADERBOARD_UPDATE to public WebSocket group "leaderboard"."""
        self._send_ws("leaderboard", "leaderboard_update", {
            "event": "LEADERBOARD_UPDATE",
            "data": top_n,
        })

    def push_admin_event(self, event_name: str, handler_type: str, data: dict):
        self._send_ws("admin_cockpit", handler_type, {
            "event": event_name,
            "data": data,
        })

    def _send_fcm(self, fcm_token: str, title: str, body: str, data: Optional[dict] = None):
        """Firebase Admin SDK push notification dispatch."""
        if not fcm_token:
            return
        creds_path = getattr(settings, 'FIREBASE_CREDENTIALS_PATH', 'firebase-creds.json')
        if not creds_path or not os.path.exists(creds_path):
            log.debug(f"FCM skipped (credentials missing at {creds_path}): {title}")
            return
        try:
            import firebase_admin
            from firebase_admin import credentials, messaging

            if not NotificationService._firebase_initialized and not firebase_admin._apps:
                cred = credentials.Certificate(creds_path)
                firebase_admin.initialize_app(cred)
                NotificationService._firebase_initialized = True

            msg = messaging.Message(
                notification=messaging.Notification(title=title, body=body),
                data={k: str(v) for k, v in (data or {}).items()},
                token=fcm_token,
            )
            messaging.send(msg)
        except Exception as e:
            log.warning(f"FCM push failed: {e}")

    def _send_ws(self, group_name: str, handler_type: str, payload: dict):
        """async_to_sync wrapper for channel_layer.group_send."""
        try:
            channel_layer = get_channel_layer()
            if channel_layer is not None:
                async_to_sync(channel_layer.group_send)(
                    group_name,
                    {
                        "type": handler_type,
                        "payload": payload,
                    },
                )
        except Exception as e:
            log.debug(f"WS broadcast skipped for {group_name}/{handler_type}: {e}")
