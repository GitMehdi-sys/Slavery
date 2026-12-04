import logging
from services.storage import private_evidence_exists, save_snapshot_base64

log = logging.getLogger('conduct.agents.evidence')


class EvidenceAgent:
    """Resolve a proposal's uploaded private evidence; snapshots are fallback evidence."""

    name = 'evidence'

    def run(self, event_data):
        key = event_data.get('evidence_clip_key', '')
        snapshot = event_data.get('snapshot_base64', '')
        try:
            snapshot_key = save_snapshot_base64(snapshot) if snapshot else ''
            if key and private_evidence_exists(key):
                return {'evidence_clip_key': key, 'evidence_status': 'available'}
            if snapshot_key and private_evidence_exists(snapshot_key):
                return {'evidence_clip_key': snapshot_key, 'evidence_status': 'available_snapshot'}
        except Exception:
            log.exception('Could not resolve private evidence object')
        return {'evidence_clip_key': '', 'evidence_status': 'missing'}
