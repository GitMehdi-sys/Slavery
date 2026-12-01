from typing import Any, Optional
from apps.alerts.models import AuditLog


class AuditService:
    """
    Append-only audit log writer. Never modifies existing records.
    Call this for every SuperAdmin action.
    """

    def log(
        self,
        admin,
        action_type: str,
        target_description: str,
        old_value: Any = None,
        new_value: Any = None,
        reason: str = '',
        ip_address: Optional[str] = None,
    ) -> AuditLog:
        """Creates and returns a new AuditLog record."""
        return AuditLog.objects.create(
            admin=admin,
            action_type=action_type,
            target_description=target_description,
            old_value=old_value,
            new_value=new_value,
            reason=reason or 'No reason provided',
            ip_address=ip_address,
        )
