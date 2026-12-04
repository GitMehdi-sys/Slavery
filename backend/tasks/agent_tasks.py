"""Independently queued conduct-pipeline agent stages."""
from datetime import datetime
from uuid import UUID, uuid4

try:
    from celery import shared_task
except ImportError:
    def shared_task(*dargs, **dkwargs):
        def decorate(func):
            func.delay = func
            return func
        return decorate(dargs[0]) if dargs and callable(dargs[0]) else decorate


def _datetime(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace('Z', '+00:00'))


@shared_task(name='conduct.agent.event_proposal')
def event_proposal_stage(event_data):
    from services.agents.proposal_agent import EventProposalAgent
    try:
        event_id = UUID(str(event_data.get('event_id'))) if event_data.get('event_id') else uuid4()
    except (TypeError, ValueError):
        event_id = uuid4()
    node_id = str(event_data.get('node_id') or 'unknown')
    stream_id = int(event_data.get('stream_id') or 0)
    from apps.detections.models import DetectionLog
    action = event_data.get('action_detected') or event_data.get('action') or 'unknown'
    if action not in dict(DetectionLog.ACTION_CHOICES):
        action = 'unknown'
    proposal = EventProposalAgent().run(event_data)
    proposal = {
        **proposal,
        'timestamp': proposal['timestamp'].isoformat(),
        'event_start': proposal['event_start'].isoformat() if proposal['event_start'] else None,
        'event_end': proposal['event_end'].isoformat() if proposal['event_end'] else None,
    }
    stage_data = dict(event_data)
    for field in ('event_start', 'event_end'):
        if isinstance(stage_data.get(field), datetime):
            stage_data[field] = stage_data[field].isoformat()
    return {
        'event_id': str(event_id),
        'node_id': node_id,
        'stream_id': stream_id,
        'action': action,
        'label': event_data.get('label', 'person'),
        'confidence': float(event_data.get('confidence', event_data.get('conf', 0.0))),
        'track_id': int(event_data.get('track_id', -1)),
        'box': event_data.get('bbox', event_data.get('box', [])),
        'face_detected': bool(event_data.get('face_detected', False)),
        'face_embedding': event_data.get('face_embedding') if event_data.get('face_detected') else None,
        'event_data': stage_data,
        'proposal': proposal,
    }


@shared_task(name='conduct.agent.evidence')
def event_evidence_stage(context):
    from services.agents.evidence_agent import EvidenceAgent
    event_data = context['event_data']
    context['evidence'] = EvidenceAgent().run(event_data)
    context.pop('event_data', None)
    return context


@shared_task(name='conduct.agent.identity')
def event_identity_stage(context):
    from services.agents.identity_agent import IdentityAgent
    identity = IdentityAgent().run(context, context['node_id'])
    context['identity'] = {
        'resolved_user_id': identity['resolved_user'].id if identity['resolved_user'] else None,
        'resolved_anonymous_id': identity['resolved_anonymous'].id if identity['resolved_anonymous'] else None,
        'identity_confidence': identity['identity_confidence'],
    }
    return context


@shared_task(name='conduct.agent.place_policy')
def event_policy_stage(context):
    from services.agents.policy_agent import PlacePolicyAgent
    policy = PlacePolicyAgent().run(
        context['node_id'], context['stream_id'], context['action'],
        _datetime(context['proposal']['timestamp']),
    )
    context['policy'] = {
        'zone_id': policy['zone'].id if policy['zone'] else None,
        'policy_id': policy['policy'].id if policy['policy'] else None,
        'evaluation': policy['evaluation'],
    }
    return context


@shared_task(name='conduct.agent.review_routing')
def event_review_stage(context):
    from apps.detections.models import DetectionLog
    from apps.identity.models import AnonymousIdentity
    from apps.policies.models import ConductPolicy, PlaceZone
    from apps.users.models import UserProfile
    from services.agents.review_routing_agent import ReviewRoutingAgent

    identity_data = context['identity']
    policy_data = context['policy']
    proposal = context['proposal']
    resolved_user = UserProfile.objects.filter(pk=identity_data['resolved_user_id']).first() if identity_data['resolved_user_id'] else None
    resolved_anonymous = AnonymousIdentity.objects.filter(pk=identity_data['resolved_anonymous_id']).first() if identity_data['resolved_anonymous_id'] else None
    zone = PlaceZone.objects.filter(pk=policy_data['zone_id']).first() if policy_data['zone_id'] else None
    policy = ConductPolicy.objects.filter(pk=policy_data['policy_id']).first() if policy_data['policy_id'] else None
    context.update({
        'identity': {
            'resolved_user': resolved_user,
            'resolved_anonymous': resolved_anonymous,
            'identity_confidence': identity_data['identity_confidence'],
        },
        'policy': {'zone': zone, 'policy': policy, 'evaluation': policy_data['evaluation']},
        'proposal': {
            **proposal,
            'timestamp': _datetime(proposal['timestamp']),
            'event_start': _datetime(proposal['event_start']),
            'event_end': _datetime(proposal['event_end']),
        },
        'event_id': UUID(context['event_id']),
    })
    detection = ReviewRoutingAgent().run(context)
    return {'detection_id': detection.id, 'event_id': str(detection.event_id), 'review_status': detection.review_status}
