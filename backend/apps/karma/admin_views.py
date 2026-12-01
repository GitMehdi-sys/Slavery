import datetime
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.alerts.models import AlertLog, AuditLog
from apps.detections.models import DetectionLog
from apps.identity.models import AnonymousIdentity
from apps.identity.serializers import AnonymousIdentitySerializer
from apps.nodes.models import EdgeNode
from apps.nodes.serializers import EdgeNodeSerializer
from apps.users.models import UserProfile
from apps.users.serializers import UserProfileSerializer
from services.audit import AuditService
from services.identity_resolver import IdentityResolverService
from services.karma_engine import KarmaEngineService
from services.notification import NotificationService
from .models import ScoringRule, AdminKarmaOverride
from .serializers import ScoringRuleSerializer, AdminKarmaOverrideSerializer


def _client_ip(request):
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


class IsSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and getattr(request.user, 'is_superadmin', False)
        )


class Is2FAVerified(BasePermission):
    message = '2FA verification required for SuperAdmin alert dispatch.'

    def has_permission(self, request, view):
        if not IsSuperAdmin().has_permission(request, view):
            return False
        user = request.user
        totp_header = request.headers.get('X-2FA-Token', '')
        if user.totp_secret and totp_header:
            try:
                import pyotp
                if pyotp.TOTP(user.totp_secret).verify(totp_header):
                    return True
            except ImportError:
                pass
        auth_token = getattr(request, 'auth', None)
        if auth_token is not None and hasattr(auth_token, 'get'):
            if auth_token.get('2fa_verified') is True:
                return True
            if auth_token.get('2fa_verified') is False:
                return False
        return not bool(user.totp_secret)


class AdminPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'


class AdminDashboardStatsView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        now = timezone.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        detections_today = DetectionLog.objects.filter(timestamp__gte=today_start).count()
        new_users_today = UserProfile.objects.filter(created_at__gte=today_start).count()
        tx_today = (
            DetectionLog.objects.filter(timestamp__gte=today_start)
            .exclude(action='unknown')
            .count()
        )
        from .models import KarmaTransaction
        karma_tx_today = KarmaTransaction.objects.filter(created_at__gte=today_start).count()
        unclaimed_count = AnonymousIdentity.objects.filter(is_claimed=False).count()
        pending_claims = AnonymousIdentity.objects.filter(claim_status='pending_review').count()

        # 24h hourly bucket series for dashboard chart
        hourly = []
        for h_offset in range(23, -1, -1):
            end_h = now - datetime.timedelta(hours=h_offset)
            start_h = end_h - datetime.timedelta(hours=1)
            cnt = KarmaTransaction.objects.filter(
                created_at__gte=start_h, created_at__lt=end_h
            ).count()
            hourly.append({
                'hour': end_h.strftime('%H:00'),
                'transactions': cnt,
            })

        recent_detections = list(
            DetectionLog.objects.select_related('resolved_user', 'resolved_anonymous')[:20]
        )
        recent_feed = [
            {
                'id': d.id,
                'nodeId': d.node_id,
                'streamId': d.stream_id,
                'trackId': d.track_id,
                'action': d.action,
                'confidence': d.confidence,
                'identity': (
                    d.resolved_user.gamertag if d.resolved_user
                    else (d.resolved_anonymous.alias if d.resolved_anonymous else 'Unresolved')
                ),
                'timestamp': d.timestamp.isoformat(),
            }
            for d in recent_detections
        ]

        return Response({
            'detections_today': detections_today,
            'new_users_today': new_users_today,
            'karma_transactions_today': karma_tx_today or tx_today,
            'unclaimed_identities': unclaimed_count,
            'pending_claims': pending_claims,
            'hourly_karma': hourly,
            'recent_detections': recent_feed,
        })


class AdminRulesView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        rules = ScoringRule.objects.all().order_by('action_key')
        return Response(ScoringRuleSerializer(rules, many=True).data)

    def post(self, request):
        serializer = ScoringRuleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rule = serializer.save(created_by=request.user)
        AuditService().log(
            admin=request.user,
            action_type='RULE_CREATE',
            target_description=f"Rule: {rule.action_key}",
            new_value=ScoringRuleSerializer(rule).data,
            reason=request.data.get('reason', 'Created scoring rule'),
            ip_address=_client_ip(request),
        )
        return Response(ScoringRuleSerializer(rule).data, status=status.HTTP_201_CREATED)


class AdminRuleDetailView(APIView):
    permission_classes = [IsSuperAdmin]

    def get_object(self, pk):
        return ScoringRule.objects.filter(id=pk).first()

    def get(self, request, pk):
        rule = self.get_object(pk)
        if rule is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(ScoringRuleSerializer(rule).data)

    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk, partial: bool):
        rule = self.get_object(pk)
        if rule is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        old_data = ScoringRuleSerializer(rule).data
        serializer = ScoringRuleSerializer(rule, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        AuditService().log(
            admin=request.user,
            action_type='RULE_EDIT',
            target_description=f"Rule: {updated.action_key}",
            old_value=old_data,
            new_value=ScoringRuleSerializer(updated).data,
            reason=request.data.get('reason', 'Updated scoring rule'),
            ip_address=_client_ip(request),
        )
        return Response(ScoringRuleSerializer(updated).data)

    def delete(self, request, pk):
        rule = self.get_object(pk)
        if rule is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        old_data = ScoringRuleSerializer(rule).data
        action_key = rule.action_key
        try:
            rule.delete()
        except Exception:
            rule.is_active = False
            rule.save(update_fields=['is_active'])
        AuditService().log(
            admin=request.user,
            action_type='RULE_DELETE',
            target_description=f"Rule: {action_key}",
            old_value=old_data,
            reason=request.data.get('reason', 'Deleted/deactivated scoring rule'),
            ip_address=_client_ip(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminKarmaOverrideView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        overrides = AdminKarmaOverride.objects.select_related(
            'admin', 'target_user', 'target_anonymous'
        )[:50]
        return Response(AdminKarmaOverrideSerializer(overrides, many=True).data)

    def post(self, request):
        target_type = request.data.get('target_type', 'user')
        target_id = request.data.get('target_id')
        delta = request.data.get('delta')
        reason = request.data.get('reason', '')

        if target_id is None or delta is None:
            return Response(
                {'detail': 'target_id and delta are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            result = KarmaEngineService().apply_manual_override(
                admin=request.user,
                target_type=target_type,
                target_id=int(target_id),
                delta=int(delta),
                reason=str(reason),
                ip_address=_client_ip(request),
            )
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_404_NOT_FOUND)

        return Response(result, status=status.HTTP_200_OK)


class AdminAlertSendView(APIView):
    permission_classes = [Is2FAVerified]

    def get(self, request):
        alerts = AlertLog.objects.filter(
            category__in=['admin_broadcast', 'admin_targeted']
        )[:50]
        return Response([
            {
                'id': str(a.id),
                'level': a.level,
                'category': a.category,
                'title': a.title,
                'message': a.message,
                'isBroadcast': a.is_broadcast,
                'targetUser': a.target_user.gamertag if a.target_user else None,
                'isRead': a.is_read,
                'createdAt': a.created_at.isoformat(),
            }
            for a in alerts
        ])

    def post(self, request):
        target_type = request.data.get('target_type', 'all')
        target_user_id = request.data.get('target_user_id')
        level = request.data.get('level', 'info')
        title = request.data.get('title', '').strip()
        message = request.data.get('message', '').strip()
        send_push = bool(request.data.get('send_push', True))

        if not title or not message:
            return Response(
                {'detail': 'title and message are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        notifier = NotificationService()
        created_alerts = []

        if target_type == 'all':
            alert = AlertLog.objects.create(
                category='admin_broadcast',
                level=level,
                title=title,
                message=message,
                is_broadcast=True,
                sent_by_admin=request.user,
            )
            notifier.notify_alert(alert, send_push=send_push)
            created_alerts.append(alert.id)
            target_desc = "All Users (Broadcast)"
        elif target_type == 'low_karma':
            low_users = UserProfile.objects.filter(total_karma__lt=0, is_active=True)
            for u in low_users:
                alert = AlertLog.objects.create(
                    category='admin_targeted',
                    level=level,
                    title=title,
                    message=message,
                    target_user=u,
                    sent_by_admin=request.user,
                )
                notifier.notify_alert(alert, send_push=send_push)
                created_alerts.append(alert.id)
            target_desc = f"Low Karma Users ({len(created_alerts)})"
        else:
            user = UserProfile.objects.filter(id=target_user_id).first()
            if user is None:
                return Response({'detail': 'Target user not found.'}, status=status.HTTP_404_NOT_FOUND)
            alert = AlertLog.objects.create(
                category='admin_targeted',
                level=level,
                title=title,
                message=message,
                target_user=user,
                sent_by_admin=request.user,
            )
            notifier.notify_alert(alert, send_push=send_push)
            created_alerts.append(alert.id)
            target_desc = f"User: {user.gamertag}"

        AuditService().log(
            admin=request.user,
            action_type='ALERT_BROADCAST',
            target_description=target_desc,
            new_value={'level': level, 'title': title, 'count': len(created_alerts)},
            reason=message[:200],
            ip_address=_client_ip(request),
        )

        return Response({'status': 'sent', 'alert_ids': created_alerts}, status=status.HTTP_201_CREATED)


class AdminUnclaimedView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        sort_by = request.query_params.get('sort', '-last_seen')
        allowed_sorts = {'-last_seen', '-total_karma', 'total_karma', 'expires_at'}
        order = sort_by if sort_by in allowed_sorts else '-last_seen'
        qs = AnonymousIdentity.objects.filter(is_claimed=False).order_by(order)
        return Response(AnonymousIdentitySerializer(qs, many=True).data)


class AdminUnclaimedDetailView(APIView):
    permission_classes = [IsSuperAdmin]

    def delete(self, request, pk):
        anon = AnonymousIdentity.objects.filter(id=pk, is_claimed=False).first()
        if anon is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        alias = anon.alias
        anon.delete()
        AuditService().log(
            admin=request.user,
            action_type='IDENTITY_DELETE',
            target_description=f"Anonymous: {alias}",
            reason=request.data.get('reason', 'Force deleted by SuperAdmin'),
            ip_address=_client_ip(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminApproveClaimView(APIView):
    permission_classes = [IsSuperAdmin]

    def post(self, request, pk):
        anon = AnonymousIdentity.objects.filter(id=pk, is_claimed=False).first()
        if anon is None or anon.pending_claim_user is None:
            return Response({'detail': 'No pending claim found.'}, status=status.HTTP_404_NOT_FOUND)
        user = anon.pending_claim_user
        result = IdentityResolverService().confirm_claim(
            user=user, anonymous_id=anon.id, force_admin_approve=True
        )
        AuditService().log(
            admin=request.user,
            action_type='IDENTITY_MERGE',
            target_description=f"{anon.alias} -> {user.gamertag}",
            new_value=result,
            reason=request.data.get('reason', 'Approved borderline biometric claim'),
            ip_address=_client_ip(request),
        )
        return Response(result)


class AdminAuditLogView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        qs = AuditLog.objects.select_related('admin').all()
        action_type = request.query_params.get('type') or request.query_params.get('action_type')
        if action_type:
            qs = qs.filter(action_type=action_type)
        search = request.query_params.get('search')
        if search:
            qs = qs.filter(
                Q(target_description__icontains=search) | Q(reason__icontains=search)
            )
        paginator = AdminPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([
            {
                'id': log.id,
                'admin': log.admin.gamertag,
                'actionType': log.action_type,
                'targetDescription': log.target_description,
                'oldValue': log.old_value,
                'newValue': log.new_value,
                'reason': log.reason,
                'ipAddress': log.ip_address,
                'createdAt': log.created_at.isoformat(),
            }
            for log in page
        ])


class AdminUserListView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        q = request.query_params.get('q', '').strip()
        qs = UserProfile.objects.all().order_by('-total_karma')
        if q:
            qs = qs.filter(Q(gamertag__icontains=q) | Q(email__icontains=q))
        return Response(UserProfileSerializer(qs[:200], many=True).data)


class AdminNodeView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        nodes = EdgeNode.objects.all()
        return Response(EdgeNodeSerializer(nodes, many=True).data)

    def patch(self, request):
        node_id = request.data.get('node_id')
        node = EdgeNode.objects.filter(node_id=node_id).first()
        if node is None:
            return Response({'detail': 'Node not found.'}, status=status.HTTP_404_NOT_FOUND)
        is_active = request.data.get('is_active')
        if is_active is not None:
            old_val = node.is_active
            node.is_active = bool(is_active)
            node.save(update_fields=['is_active'])
            AuditService().log(
                admin=request.user,
                action_type='NODE_TOGGLE',
                target_description=f"Node: {node.node_id}",
                old_value={'is_active': old_val},
                new_value={'is_active': node.is_active},
                reason=request.data.get('reason', 'Toggled node active status'),
                ip_address=_client_ip(request),
            )
        return Response(EdgeNodeSerializer(node).data)
