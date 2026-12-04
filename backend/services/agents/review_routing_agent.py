from apps.detections.models import DetectionAuditEvent, DetectionLog
from django.db import IntegrityError, transaction
from services.notification import NotificationService


class ReviewRoutingAgent:
    """Persist a pending event and notify reviewers; never approves or scores it."""

    name = 'review_routing'

    def run(self, context):
        try:
            with transaction.atomic():
                det = DetectionLog.objects.create(
                    event_id=context['event_id'],
                    node_id=context['node_id'],
                    stream_id=context['stream_id'],
                    label=context['label'],
                    action=context['action'],
                    confidence=context['confidence'],
                    track_id=context['track_id'],
                    box=context['box'],
                    face_detected=context['face_detected'],
                    face_embedding=context['face_embedding'],
                    resolved_user=context['identity']['resolved_user'],
                    resolved_anonymous=context['identity']['resolved_anonymous'],
                    identity_confidence=context['identity']['identity_confidence'],
                    timestamp=context['proposal']['timestamp'],
                    event_start=context['proposal']['event_start'],
                    event_end=context['proposal']['event_end'],
                    object_tracks=context['proposal']['object_tracks'],
                    temporal_model=context['proposal']['temporal_model'],
                    evidence_clip_key=context['evidence']['evidence_clip_key'],
                    zone=context['policy']['zone'],
                    policy=context['policy']['policy'],
                    policy_evaluation=context['policy']['evaluation'],
                    review_status='pending',
                )
        except IntegrityError:
            duplicate = DetectionLog.objects.filter(event_id=context['event_id']).first()
            if duplicate:
                return duplicate
            raise
        agent_runs = [
            {'agent': 'event_proposal', 'status': context['proposal']['proposal_status']},
            {'agent': 'evidence', 'status': context['evidence']['evidence_status']},
            {'agent': 'identity_resolution', 'status': 'resolved' if det.resolved_user_id or det.resolved_anonymous_id else 'unresolved'},
            {'agent': 'place_policy', 'status': context['policy']['evaluation']['reason']},
            {'agent': self.name, 'status': 'pending_review'},
        ]
        DetectionAuditEvent.objects.create(
            detection=det,
            event_type='created',
            details={
                'agents': agent_runs,
                'policy_evaluation': context['policy']['evaluation'],
                'evidence_available': context['evidence']['evidence_status'] != 'missing',
            },
        )
        NotificationService().push_admin_event(
            'LIVE_DETECTION', 'live_detection', {
                'detectionId': det.id,
                'eventId': str(det.event_id),
                'nodeId': det.node_id,
                'streamId': det.stream_id,
                'trackId': det.track_id,
                'action': det.action,
                'confidence': det.confidence,
                'reviewStatus': det.review_status,
                'evidenceAvailable': context['evidence']['evidence_status'] != 'missing',
                'identity': (
                    det.resolved_user.gamertag if det.resolved_user
                    else (det.resolved_anonymous.alias if det.resolved_anonymous else 'Unresolved')
                ),
                'karmaAwarded': 0,
                'timestamp': det.timestamp.isoformat(),
            },
        )
        return det
