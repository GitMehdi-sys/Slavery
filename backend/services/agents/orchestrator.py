from uuid import UUID, uuid4

from .evidence_agent import EvidenceAgent
from .identity_agent import IdentityAgent
from .policy_agent import PlacePolicyAgent
from .proposal_agent import EventProposalAgent
from .review_routing_agent import ReviewRoutingAgent


class ConductEventOrchestrator:
    """Runs independent domain agents in a fixed, auditable order inside the Celery consumer."""

    def __init__(self):
        self.proposal_agent = EventProposalAgent()
        self.evidence_agent = EvidenceAgent()
        self.identity_agent = IdentityAgent()
        self.policy_agent = PlacePolicyAgent()
        self.review_agent = ReviewRoutingAgent()

    def enqueue(self, event_data):
        """Dispatch each agent as its own Celery stage, preserving pipeline order."""
        try:
            from celery import chain
            from tasks.agent_tasks import (
                event_evidence_stage,
                event_identity_stage,
                event_policy_stage,
                event_proposal_stage,
                event_review_stage,
            )
        except ImportError:
            detection = self.run(event_data)
            return {'detection_id': detection.id, 'review_status': detection.review_status}
        workflow = chain(
            event_proposal_stage.s(event_data),
            event_evidence_stage.s(),
            event_identity_stage.s(),
            event_policy_stage.s(),
            event_review_stage.s(),
        )
        result = workflow.apply_async()
        return {'workflow_id': result.id, 'status': 'queued'}

    def run(self, event_data):
        try:
            event_id = UUID(str(event_data.get('event_id'))) if event_data.get('event_id') else uuid4()
        except (TypeError, ValueError):
            event_id = uuid4()

        node_id = str(event_data.get('node_id') or 'unknown')
        stream_id = int(event_data.get('stream_id') or 0)
        action = event_data.get('action_detected') or event_data.get('action') or 'unknown'
        from apps.detections.models import DetectionLog
        if action not in dict(DetectionLog.ACTION_CHOICES):
            action = 'unknown'
        proposal = self.proposal_agent.run(event_data)
        evidence = self.evidence_agent.run(event_data)
        identity = self.identity_agent.run(event_data, node_id)
        policy = self.policy_agent.run(node_id, stream_id, action, proposal['timestamp'])

        context = {
            'event_id': event_id,
            'node_id': node_id,
            'stream_id': stream_id,
            'action': action,
            'label': event_data.get('label', 'person'),
            'confidence': float(event_data.get('confidence', event_data.get('conf', 0.0))),
            'track_id': int(event_data.get('track_id', -1)),
            'box': event_data.get('bbox', event_data.get('box', [])),
            'face_detected': bool(event_data.get('face_detected', False)),
            'face_embedding': event_data.get('face_embedding') if event_data.get('face_detected') else None,
            'proposal': proposal,
            'evidence': evidence,
            'identity': identity,
            'policy': policy,
        }
        return self.review_agent.run(context)
