import logging

log = logging.getLogger('conduct.agents.identity')


class IdentityAgent:
    """Runs the existing face resolver; outputs remain reviewable, not ground truth."""

    name = 'identity_resolution'

    def run(self, event_data, node_id):
        if not (event_data.get('face_detected') and event_data.get('face_embedding')):
            return {'resolved_user': None, 'resolved_anonymous': None, 'identity_confidence': 0.0}
        from apps.identity.models import AnonymousIdentity
        from apps.users.models import UserProfile
        from services.identity_resolver import IdentityResolverService

        try:
            result = IdentityResolverService().resolve(event_data['face_embedding'], node_id=node_id)
        except Exception:
            log.exception('Identity resolution failed; keeping conduct event unresolved')
            return {'resolved_user': None, 'resolved_anonymous': None, 'identity_confidence': 0.0}
        if result.get('type') == 'user':
            user = UserProfile.objects.filter(id=result.get('id')).first()
            return {'resolved_user': user, 'resolved_anonymous': None, 'identity_confidence': float(result.get('confidence', 0.0))}
        anonymous = AnonymousIdentity.objects.filter(id=result.get('id')).first()
        return {'resolved_user': None, 'resolved_anonymous': anonymous, 'identity_confidence': float(result.get('confidence', 0.0))}
