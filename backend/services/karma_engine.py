import logging
import threading
import time
from typing import Optional
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.users.models import UserProfile
from apps.identity.models import AnonymousIdentity
from apps.karma.models import ScoringRule, KarmaTransaction, AdminKarmaOverride
from apps.detections.models import DetectionLog
from services.audit import AuditService
from services.notification import NotificationService

log = logging.getLogger("slavery.karma_engine")

# Thread-safe in-memory fallback when Redis server is unavailable in local dev/tests
_mem_lock = threading.RLock()
_mem_cooldowns: dict[str, float] = {}
_mem_daily_caps: dict[str, int] = {}


def _get_redis_client():
    try:
        import redis
        client = redis.from_url(settings.REDIS_URL, socket_connect_timeout=0.5, socket_timeout=0.5)
        client.ping()
        return client
    except Exception:
        return None


class KarmaEngineService:
    """
    Core scoring engine. Validates, deduplicates, and applies karma transactions.
    Uses Redis for cooldown and daily cap tracking (with in-memory fallback in dev).
    """

    def process_event(
        self,
        identity_type: str,
        identity_id: int,
        action_key: str,
        node_id: str,
        detection_log_id: Optional[int] = None,
        snapshot_key: str = '',
    ) -> Optional[dict]:
        """
        Main entry point called after identity resolution.
        Returns created KarmaTransaction dict or None if blocked by cooldown/cap/missing rule.
        """
        rule = ScoringRule.objects.filter(action_key=action_key, is_active=True).first()
        if rule is None:
            return None

        if self._check_cooldown(identity_type, identity_id, action_key, rule.cooldown_seconds):
            log.debug(f"Cooldown blocked: {identity_type}:{identity_id}:{action_key}")
            return None

        if self._check_daily_cap(identity_type, identity_id, action_key, rule.daily_cap):
            log.debug(f"Daily cap blocked: {identity_type}:{identity_id}:{action_key}")
            return None

        sign = '+' if rule.point_delta > 0 else ''
        delta_str = f"{sign}{rule.point_delta}"
        try:
            description = rule.description_template.format(delta=delta_str)
        except Exception:
            description = f"{rule.label} ({delta_str})"

        detection_obj = None
        if detection_log_id is not None:
            detection_obj = DetectionLog.objects.filter(id=detection_log_id).first()

        with transaction.atomic():
            user_obj = None
            anon_obj = None

            if identity_type == 'user':
                user_obj = UserProfile.objects.select_for_update().get(id=identity_id)
                new_total = user_obj.total_karma + rule.point_delta
                user_obj.total_karma = new_total
                user_obj.compute_level()
                user_obj.last_active_date = timezone.localdate()
                user_obj.save(update_fields=['total_karma', 'level', 'last_active_date'])
            elif identity_type == 'anonymous':
                anon_obj = AnonymousIdentity.objects.select_for_update().get(id=identity_id)
                new_total = anon_obj.total_karma + rule.point_delta
                anon_obj.total_karma = new_total
                anon_obj.save(update_fields=['total_karma'])
            else:
                raise ValueError(f"Unsupported identity_type: {identity_type}")

            tx = KarmaTransaction.objects.create(
                user=user_obj,
                anonymous_identity=anon_obj,
                rule=rule,
                delta=rule.point_delta,
                description=description,
                snapshot_key=snapshot_key,
                node_id=node_id,
                detection_log=detection_obj,
                balance_after=new_total,
            )

        self._record_cooldown_and_cap(
            identity_type, identity_id, action_key, rule.cooldown_seconds
        )

        # Notify live feeds + check achievements
        notifier = NotificationService()
        notifier.notify_karma_awarded(tx)

        if user_obj is not None:
            try:
                from tasks.celery_tasks import check_achievements
                check_achievements(user_obj.id)
            except Exception as e:
                log.warning(f"Achievement check error: {e}")

        return {
            "id": tx.id,
            "identity_type": identity_type,
            "identity_id": identity_id,
            "action_key": rule.action_key,
            "delta": tx.delta,
            "balance_after": tx.balance_after,
            "description": tx.description,
            "node_id": tx.node_id,
            "created_at": tx.created_at.isoformat(),
        }

    def _check_cooldown(
        self, identity_type: str, identity_id: int, action_key: str, cooldown_seconds: int
    ) -> bool:
        """Returns True if within cooldown period (block event)."""
        if cooldown_seconds <= 0:
            return False
        key = f"cd:{identity_type}:{identity_id}:{action_key}"
        client = _get_redis_client()
        if client is not None:
            return bool(client.exists(key))

        with _mem_lock:
            expires_at = _mem_cooldowns.get(key, 0.0)
            return time.time() < expires_at

    def _check_daily_cap(
        self, identity_type: str, identity_id: int, action_key: str, daily_cap: int
    ) -> bool:
        """Returns True if daily cap exceeded (block event)."""
        if daily_cap <= 0:
            return False
        today = timezone.localdate().isoformat()
        key = f"cap:{identity_type}:{identity_id}:{action_key}:{today}"
        client = _get_redis_client()
        if client is not None:
            val = client.get(key)
            return int(val or 0) >= daily_cap

        with _mem_lock:
            return _mem_daily_caps.get(key, 0) >= daily_cap

    def _record_cooldown_and_cap(
        self, identity_type: str, identity_id: int, action_key: str, cooldown_seconds: int
    ):
        today = timezone.localdate().isoformat()
        cd_key = f"cd:{identity_type}:{identity_id}:{action_key}"
        cap_key = f"cap:{identity_type}:{identity_id}:{action_key}:{today}"

        client = _get_redis_client()
        if client is not None:
            if cooldown_seconds > 0:
                client.setex(cd_key, cooldown_seconds, "1")
            pipe = client.pipeline()
            pipe.incr(cap_key, 1)
            pipe.expire(cap_key, 86400)
            pipe.execute()
            return

        with _mem_lock:
            if cooldown_seconds > 0:
                _mem_cooldowns[cd_key] = time.time() + cooldown_seconds
            _mem_daily_caps[cap_key] = _mem_daily_caps.get(cap_key, 0) + 1

    def apply_manual_override(
        self,
        admin: UserProfile,
        target_type: str,
        target_id: int,
        delta: int,
        reason: str,
        ip_address: Optional[str] = None,
    ) -> dict:
        """SuperAdmin direct point adjustment. Always bypasses cooldown/cap and logs to AuditLog."""
        if not reason or not reason.strip():
            raise ValueError("A reason is mandatory for manual karma overrides.")

        with transaction.atomic():
            target_user = None
            target_anon = None
            if target_type == 'user':
                target_user = UserProfile.objects.select_for_update().get(id=target_id)
                old_total = target_user.total_karma
                new_total = old_total + delta
                target_user.total_karma = new_total
                target_user.compute_level()
                target_user.save(update_fields=['total_karma', 'level'])
                target_desc = f"User: {target_user.gamertag}"
            elif target_type == 'anonymous':
                target_anon = AnonymousIdentity.objects.select_for_update().get(id=target_id)
                old_total = target_anon.total_karma
                new_total = old_total + delta
                target_anon.total_karma = new_total
                target_anon.save(update_fields=['total_karma'])
                target_desc = f"Anonymous: {target_anon.alias}"
            else:
                raise ValueError("target_type must be 'user' or 'anonymous'")

            override = AdminKarmaOverride.objects.create(
                admin=admin,
                target_user=target_user,
                target_anonymous=target_anon,
                delta=delta,
                reason=reason,
                old_total=old_total,
                new_total=new_total,
            )

            rule, _ = ScoringRule.objects.get_or_create(
                action_key='admin_override',
                defaults={
                    'label': 'SuperAdmin Override',
                    'point_delta': 0,
                    'description_template': 'Manual adjustment: {delta}',
                    'cooldown_seconds': 0,
                    'daily_cap': 9999,
                    'is_active': False,
                },
            )

            tx = KarmaTransaction.objects.create(
                user=target_user,
                anonymous_identity=target_anon,
                rule=rule,
                delta=delta,
                description=f"[Admin Override] {reason}",
                node_id='admin-cockpit',
                balance_after=new_total,
            )

            AuditService().log(
                admin=admin,
                action_type='KARMA_OVERRIDE',
                target_description=target_desc,
                old_value={'total_karma': old_total},
                new_value={'total_karma': new_total, 'delta': delta},
                reason=reason,
                ip_address=ip_address,
            )

        NotificationService().notify_karma_awarded(tx)

        return {
            "override_id": override.id,
            "target_type": target_type,
            "target_id": target_id,
            "delta": delta,
            "old_total": old_total,
            "new_total": new_total,
            "reason": reason,
        }
