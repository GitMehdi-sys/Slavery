import datetime
from pathlib import Path
import mimetypes
from django.conf import settings
from django.db.models import Sum
from django.http import FileResponse, Http404, StreamingHttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.models import UserProfile
from apps.identity.models import AnonymousIdentity
from apps.gamification.models import UserAchievement
from services.storage import verify_local_snapshot_signature
from .models import ScoringRule, KarmaTransaction
from .serializers import KarmaTransactionSerializer, ScoringRuleSerializer


def _serialize_public_user(user: UserProfile, rank: int = 0) -> dict:
    """Strictly anonymized public identity payload (never exposes email, real name, or face data)."""
    return {
        'id': f"user_{user.id}",
        'rawId': user.id,
        'isRegistered': True,
        'displayName': user.gamertag,
        'avatarUrl': user.avatar_url or None,
        'totalKarma': user.total_karma,
        'rank': user.karma_rank or rank,
        'tier': user.level,
        'achievementCount': user.achievements.count(),
        'streakDays': user.streak_days,
    }


def _serialize_public_anon(anon: AnonymousIdentity, rank: int = 0) -> dict:
    tier = 'citizen' if anon.total_karma >= 0 else ('delinquent' if anon.total_karma >= -50 else 'outlaw')
    return {
        'id': f"anon_{anon.id}",
        'rawId': anon.id,
        'isRegistered': False,
        'displayName': anon.alias,
        'avatarUrl': None,
        'totalKarma': anon.total_karma,
        'rank': rank,
        'tier': tier,
        'achievementCount': 0,
        'streakDays': 0,
    }


class LeaderboardPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 200


class LeaderboardView(APIView):
    """
    Public leaderboard ordered by total_karma DESC (or ASC for type=bottom).
    Supports ?period=week|month|all&type=top|bottom&include_anonymous=true|false
    """
    permission_classes = [AllowAny]

    def get(self, request):
        period = request.query_params.get('period', 'all')
        board_type = request.query_params.get('type', 'top')
        include_anon = request.query_params.get('include_anonymous', 'true').lower() != 'false'

        since = None
        if period == 'week':
            since = timezone.now() - datetime.timedelta(days=7)
        elif period == 'month':
            since = timezone.now() - datetime.timedelta(days=30)

        week_ago = timezone.now() - datetime.timedelta(days=7)
        users = list(UserProfile.objects.filter(is_active=True))
        anons = list(AnonymousIdentity.objects.filter(is_claimed=False)) if include_anon else []

        entries = []
        for u in users:
            weekly_delta = (
                KarmaTransaction.objects.filter(user=u, created_at__gte=week_ago)
                .aggregate(s=Sum('delta'))['s'] or 0
            )
            score = u.total_karma
            if since is not None:
                score = (
                    KarmaTransaction.objects.filter(user=u, created_at__gte=since)
                    .aggregate(s=Sum('delta'))['s'] or 0
                )
            entries.append({
                'score': score,
                'weeklyDelta': weekly_delta,
                'identity': _serialize_public_user(u),
            })

        for a in anons:
            weekly_delta = (
                KarmaTransaction.objects.filter(anonymous_identity=a, created_at__gte=week_ago)
                .aggregate(s=Sum('delta'))['s'] or 0
            )
            score = a.total_karma
            if since is not None:
                score = (
                    KarmaTransaction.objects.filter(anonymous_identity=a, created_at__gte=since)
                    .aggregate(s=Sum('delta'))['s'] or 0
                )
            entries.append({
                'score': score,
                'weeklyDelta': weekly_delta,
                'identity': _serialize_public_anon(a),
            })

        reverse = board_type != 'bottom'
        entries.sort(key=lambda x: x['score'], reverse=reverse)

        formatted = []
        for idx, item in enumerate(entries, start=1):
            ident = item['identity']
            ident['rank'] = idx
            formatted.append({
                'rank': idx,
                'identity': ident,
                'totalKarma': item['score'],
                'weeklyDelta': item['weeklyDelta'],
            })

        paginator = LeaderboardPagination()
        page = paginator.paginate_queryset(formatted, request)
        return paginator.get_paginated_response(page)


class PublicRulesView(APIView):
    """Public read of active scoring rules (Code of Conduct)."""
    permission_classes = [AllowAny]

    def get(self, request):
        rules = ScoringRule.objects.filter(is_active=True).order_by('-point_delta', 'action_key')
        return Response(ScoringRuleSerializer(rules, many=True).data)


class MyKarmaHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = KarmaTransaction.objects.filter(user=request.user).select_related('rule')
        action_key = request.query_params.get('action_key')
        if action_key:
            qs = qs.filter(rule__action_key=action_key)
        delta_type = request.query_params.get('delta_type')
        if delta_type == 'positive':
            qs = qs.filter(delta__gt=0)
        elif delta_type == 'negative':
            qs = qs.filter(delta__lt=0)

        paginator = LeaderboardPagination()
        page = paginator.paginate_queryset(qs, request)
        serializer = KarmaTransactionSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class MyStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        return Response({
            'total_karma': user.total_karma,
            'rank': user.karma_rank,
            'level': user.level,
            'streak_days': user.streak_days,
            'achievements_count': user.achievements.count(),
            'face_enrolled': user.face_enrolled,
        })


class PublicProfileView(APIView):
    """
    Public anonymized profile for a user or anonymous identity.
    Accepts numeric ID or 'user_<id>' / 'anon_<id>'.
    """
    permission_classes = [AllowAny]

    def get(self, request, pk):
        raw_id = str(pk)
        if raw_id.startswith('anon_'):
            anon_id = int(raw_id.split('_', 1)[1])
            anon = AnonymousIdentity.objects.filter(id=anon_id).first()
            if anon is None:
                return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
            txs = KarmaTransaction.objects.filter(anonymous_identity=anon).select_related('rule')[:30]
            return Response({
                'profile': _serialize_public_anon(anon),
                'history': KarmaTransactionSerializer(txs, many=True).data,
                'achievements': [],
            })

        user_id = int(raw_id.split('_', 1)[1]) if raw_id.startswith('user_') else int(raw_id)
        user = UserProfile.objects.filter(id=user_id, is_active=True).first()
        if user is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        txs = KarmaTransaction.objects.filter(user=user).select_related('rule')[:30]
        unlocked = UserAchievement.objects.filter(user=user).select_related('achievement')
        achievements_data = [
            {
                'id': str(ua.achievement.id),
                'code': ua.achievement.code,
                'title': ua.achievement.title,
                'description': ua.achievement.description,
                'badgeIconUrl': ua.achievement.badge_icon_url,
                'unlockedAt': ua.unlocked_at.isoformat(),
            }
            for ua in unlocked
        ]

        return Response({
            'profile': _serialize_public_user(user),
            'history': KarmaTransactionSerializer(txs, many=True).data,
            'achievements': achievements_data,
        })


class SnapshotSignedView(APIView):
    """Serve locally stored private snapshots only with a valid HMAC signature and non-expired TTL."""
    permission_classes = [AllowAny]

    def get(self, request):
        key = request.query_params.get('key', '')
        exp_str = request.query_params.get('exp', '0')
        sig = request.query_params.get('sig', '')
        try:
            exp = int(exp_str)
        except ValueError:
            raise Http404("Invalid expiry")

        if not key or not (key.startswith('snapshots/') or key.startswith('evidence/')) or not sig or not verify_local_snapshot_signature(key, exp, sig):
            return Response({'detail': 'Signed snapshot URL expired or invalid.'}, status=status.HTTP_403_FORBIDDEN)

        base_dir = (Path(settings.MEDIA_ROOT) / 'private_snapshots').resolve()
        target = (base_dir / key).resolve()
        if base_dir not in target.parents or not target.is_file():
            raise Http404("Snapshot not found")
        content_type, _ = mimetypes.guess_type(target.name)
        if content_type not in ('image/jpeg', 'image/png', 'video/mp4', 'video/webm'):
            raise Http404('Unsupported evidence type')
        file_size = target.stat().st_size
        range_header = request.headers.get('Range')
        response_headers = {
            'Accept-Ranges': 'bytes',
            'Content-Disposition': f'inline; filename="{target.name}"',
            'X-Content-Type-Options': 'nosniff',
            'Cache-Control': 'private, no-store',
        }
        if not range_header:
            response = FileResponse(open(target, 'rb'), content_type=content_type)
            for name, value in response_headers.items():
                response[name] = value
            return response

        try:
            unit, byte_range = range_header.split('=', 1)
            start_str, end_str = byte_range.split('-', 1)
            if unit != 'bytes':
                raise ValueError
            start = int(start_str) if start_str else max(0, file_size - int(end_str))
            end = min(int(end_str), file_size - 1) if end_str and start_str else file_size - 1
            if start < 0 or end < start or start >= file_size:
                raise ValueError
        except (ValueError, IndexError):
            return Response(status=416, headers={'Content-Range': f'bytes */{file_size}', **response_headers})

        length = end - start + 1
        handle = open(target, 'rb')
        handle.seek(start)

        def chunks():
            remaining = length
            try:
                while remaining:
                    chunk = handle.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
            finally:
                handle.close()

        response = StreamingHttpResponse(chunks(), status=206, content_type=content_type)
        response['Content-Length'] = str(length)
        response['Content-Range'] = f'bytes {start}-{end}/{file_size}'
        for name, value in response_headers.items():
            response[name] = value
        return response
