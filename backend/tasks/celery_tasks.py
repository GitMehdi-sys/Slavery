import datetime
import logging
from django.db.models import Sum
from django.utils import timezone

log = logging.getLogger("slavery.tasks")

try:
    from celery import shared_task
except ImportError:
    def shared_task(*dargs, **dkwargs):
        """Fallback decorator when celery is not installed in local dev."""
        def _wrap(func):
            def _delay(*args, **kwargs):
                return func(*args, **kwargs)
            func.delay = _delay
            return func
        if dargs and callable(dargs[0]):
            return _wrap(dargs[0])
        return _wrap


@shared_task
def resolve_identity_and_score(event_data: dict):
    """
    Main async pipeline per detection event.
    1. If face_detected: call IdentityResolverService.resolve(embedding)
    2. Persist DetectionLog
    3. Store snapshot to S3/MinIO (or private local fallback)
    4. Call KarmaEngineService.process_event(identity, action_key)
    5. Send live event to admin_cockpit WebSocket group
    """
    from apps.detections.models import DetectionLog
    from apps.users.models import UserProfile
    from apps.identity.models import AnonymousIdentity
    from services.identity_resolver import IdentityResolverService
    from services.karma_engine import KarmaEngineService
    from services.notification import NotificationService
    from services.storage import save_snapshot_base64

    node_id = event_data.get('node_id', 'unknown')
    stream_id = int(event_data.get('stream_id', 0))
    track_id = int(event_data.get('track_id', -1))
    action_key = event_data.get('action_detected') or event_data.get('action') or 'unknown'
    confidence = float(event_data.get('confidence', event_data.get('conf', 0.0)))
    bbox = event_data.get('bbox', event_data.get('box', []))
    face_detected = bool(event_data.get('face_detected', False))
    face_embedding = event_data.get('face_embedding')
    snapshot_b64 = event_data.get('snapshot_base64', '')

    snapshot_key = save_snapshot_base64(snapshot_b64) if snapshot_b64 else ''

    resolved = None
    resolved_user = None
    resolved_anon = None
    identity_conf = 0.0

    if face_detected and face_embedding:
        resolver = IdentityResolverService()
        resolved = resolver.resolve(face_embedding, node_id=node_id)
        identity_conf = float(resolved.get('confidence', 0.0))
        if resolved['type'] == 'user':
            resolved_user = UserProfile.objects.filter(id=resolved['id']).first()
        else:
            resolved_anon = AnonymousIdentity.objects.filter(id=resolved['id']).first()

    det = DetectionLog.objects.create(
        node_id=node_id,
        stream_id=stream_id,
        label=event_data.get('label', 'person'),
        action=action_key if action_key in dict(DetectionLog.ACTION_CHOICES) else 'unknown',
        confidence=confidence,
        track_id=track_id,
        box=bbox,
        face_detected=face_detected,
        face_embedding=face_embedding if face_detected else None,
        resolved_user=resolved_user,
        resolved_anonymous=resolved_anon,
        identity_confidence=identity_conf,
    )

    tx_result = None
    if resolved is not None and action_key and action_key != 'unknown':
        engine = KarmaEngineService()
        tx_result = engine.process_event(
            identity_type=resolved['type'],
            identity_id=resolved['id'],
            action_key=action_key,
            node_id=node_id,
            detection_log_id=det.id,
            snapshot_key=snapshot_key,
        )

    NotificationService().push_admin_event(
        'LIVE_DETECTION',
        'live_detection',
        {
            'detectionId': det.id,
            'nodeId': node_id,
            'streamId': stream_id,
            'trackId': track_id,
            'action': action_key,
            'confidence': confidence,
            'faceDetected': face_detected,
            'identity': (
                resolved_user.gamertag if resolved_user
                else (resolved_anon.alias if resolved_anon else 'Unresolved')
            ),
            'karmaAwarded': tx_result['delta'] if tx_result else 0,
            'timestamp': det.timestamp.isoformat(),
        },
    )
    return {'detection_id': det.id, 'transaction': tx_result}


@shared_task
def check_achievements(user_id: int):
    """
    After every karma transaction, check if user unlocked any new achievements.
    """
    from apps.users.models import UserProfile
    from apps.gamification.models import Achievement, UserAchievement
    from apps.karma.models import KarmaTransaction
    from services.notification import NotificationService

    user = UserProfile.objects.filter(id=user_id).first()
    if user is None:
        return []

    unlocked_ids = set(
        UserAchievement.objects.filter(user=user).values_list('achievement_id', flat=True)
    )
    newly_unlocked = []
    notifier = NotificationService()

    for ach in Achievement.objects.filter(is_active=True):
        if ach.id in unlocked_ids:
            continue
        criteria = ach.criteria_json or {}
        met = True

        if 'total_karma_gte' in criteria:
            if user.total_karma < int(criteria['total_karma_gte']):
                met = False

        if met and 'streak_days_gte' in criteria:
            if user.streak_days < int(criteria['streak_days_gte']):
                met = False

        if met and 'positive_acts_last_7_days' in criteria:
            since = timezone.now() - datetime.timedelta(days=7)
            count = KarmaTransaction.objects.filter(
                user=user, delta__gt=0, created_at__gte=since
            ).count()
            if count < int(criteria['positive_acts_last_7_days']):
                met = False

        if met and 'action_key_count' in criteria:
            cfg = criteria['action_key_count']
            key = cfg.get('key')
            req_count = int(cfg.get('count', 1))
            count = KarmaTransaction.objects.filter(
                user=user, rule__action_key=key
            ).count()
            if count < req_count:
                met = False

        if met and criteria:
            ua = UserAchievement.objects.create(user=user, achievement=ach)
            notifier.notify_achievement_unlocked(ua)
            newly_unlocked.append(ach.code)

    return newly_unlocked


@shared_task
def rerank_leaderboard():
    """
    Recomputes karma_rank for all UserProfile records and pushes LEADERBOARD_UPDATE.
    """
    from apps.users.models import UserProfile
    from services.notification import NotificationService

    users = list(UserProfile.objects.filter(is_active=True).order_by('-total_karma', 'id'))
    to_update = []
    top_n = []
    for idx, user in enumerate(users, start=1):
        if user.karma_rank != idx:
            user.karma_rank = idx
            to_update.append(user)
        if idx <= 20:
            top_n.append({
                'rank': idx,
                'identity': {
                    'id': f"user_{user.id}",
                    'isRegistered': True,
                    'displayName': user.gamertag,
                    'avatarUrl': user.avatar_url or None,
                    'totalKarma': user.total_karma,
                    'rank': idx,
                    'tier': user.level,
                    'achievementCount': user.achievements.count(),
                    'streakDays': user.streak_days,
                },
                'totalKarma': user.total_karma,
                'weeklyDelta': 0,
            })

    if to_update:
        UserProfile.objects.bulk_update(to_update, ['karma_rank'])

    NotificationService().push_leaderboard_update(top_n)
    return len(users)


@shared_task
def purge_expired_anonymous():
    """
    Deletes AnonymousIdentity records where expires_at < now() AND is_claimed=False.
    Logs deletion count to system alerts.
    """
    from apps.identity.models import AnonymousIdentity
    from apps.alerts.models import AlertLog

    now = timezone.now()
    qs = AnonymousIdentity.objects.filter(is_claimed=False, expires_at__lt=now)
    deleted_count, _ = qs.delete()

    AlertLog.objects.create(
        category='summary',
        level='info',
        title='Expired Anonymous Identities Purged',
        message=f'Purged {deleted_count} expired unclaimed anonymous identities (60-day TTL).',
    )
    return deleted_count


@shared_task(bind=True, max_retries=3)
def send_push_notification(self, fcm_token: str, title: str, body: str, data: dict):
    """Dispatches Firebase FCM push to a single device token."""
    from services.notification import NotificationService
    try:
        NotificationService()._send_fcm(fcm_token, title, body, data)
    except Exception as exc:
        if hasattr(self, 'retry'):
            raise self.retry(exc=exc, countdown=10)
        raise


@shared_task
def generate_daily_report():
    """Compiles daily summary and pushes to admin_cockpit WS group."""
    from apps.detections.models import DetectionLog
    from apps.users.models import UserProfile
    from apps.identity.models import AnonymousIdentity
    from apps.alerts.models import AlertLog
    from services.notification import NotificationService

    since = timezone.now() - datetime.timedelta(days=1)
    det_count = DetectionLog.objects.filter(timestamp__gte=since).count()
    new_users = UserProfile.objects.filter(created_at__gte=since).count()
    claims = AnonymousIdentity.objects.filter(claimed_at__gte=since).count()

    top_user = UserProfile.objects.order_by('-total_karma').first()
    bottom_user = UserProfile.objects.order_by('total_karma').first()

    msg = (
        f"Detections: {det_count} | New Users: {new_users} | Claims: {claims} | "
        f"Top: {top_user.gamertag if top_user else 'N/A'} | "
        f"Bottom: {bottom_user.gamertag if bottom_user else 'N/A'}"
    )
    alert = AlertLog.objects.create(
        category='summary',
        level='info',
        title='Daily Karma & Surveillance Report',
        message=msg,
    )
    NotificationService().push_admin_event(
        'ALERT_ECHO',
        'alert_echo',
        {'id': str(alert.id), 'title': alert.title, 'message': alert.message, 'level': alert.level},
    )
    return msg


@shared_task
def update_streaks():
    """Updates daily activity streaks for all registered users."""
    from apps.users.models import UserProfile

    today = timezone.localdate()
    yesterday = today - datetime.timedelta(days=1)
    updated = []
    for user in UserProfile.objects.filter(is_active=True):
        if user.last_active_date == yesterday:
            user.streak_days += 1
            updated.append(user)
        elif user.last_active_date is None or (today - user.last_active_date).days > 1:
            if user.streak_days != 0:
                user.streak_days = 0
                updated.append(user)
    if updated:
        UserProfile.objects.bulk_update(updated, ['streak_days'])
    return len(updated)
