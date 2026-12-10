"""Append-only security audit events (SRS FR-AUDIT-01).

Never store raw case text, extracted PII, document bytes or secrets here.
`metadata` is for non-sensitive operational details only.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import UUID

from pydantic import Field

from app.shared.enums.statuses import AuditAction, AuditOutcome
from app.shared.schemas.common import IDMixin


class AuditEvent(IDMixin):
    actor_id: UUID
    organization_id: UUID
    case_id: Optional[UUID] = None
    action: AuditAction
    outcome: AuditOutcome
    request_id: Optional[str] = None
    correlation_id: Optional[UUID] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Dict[str, Any] = Field(default_factory=dict)
