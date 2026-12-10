"""Security audit trail: ``AuditEvent`` rows in an append-only table.

Rules (contract section 5.9 / 11): every security rejection writes
``AuditEvent(ACCESS_DENIED, DENIED)``; metadata never holds case text, questions,
PII or secrets. Writing is best effort: a failed audit write is logged and never
turns a denial into an allow, nor a success into a failure.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional
from uuid import UUID, uuid4

from psycopg import Connection

from app.shared.enums.statuses import AuditAction, AuditOutcome
from app.shared.schemas.audit import AuditEvent

log = logging.getLogger("sanad.audit")

_FORBIDDEN_KEYS = {"question", "answer", "text", "content", "quote", "quoted_text", "password", "token",
                   "signature", "secret", "authorization", "body"}
_MAX_VALUE = 200


def safe_metadata(metadata: Dict[str, Any]) -> Dict[str, Any]:
    """Keep only short scalar values under non-sensitive keys."""
    clean: Dict[str, Any] = {}
    for key, value in metadata.items():
        if key.lower() in _FORBIDDEN_KEYS:
            continue
        if value is None or isinstance(value, (bool, int, float)):
            clean[key] = value
        elif isinstance(value, str):
            clean[key] = value[:_MAX_VALUE]
        elif isinstance(value, UUID):
            clean[key] = str(value)
    return clean


def as_uuid(value: object) -> Optional[UUID]:
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def write_event(conn: Connection, event: AuditEvent) -> None:
    conn.execute(
        """
        INSERT INTO audit_events (id, actor_id, organization_id, case_id, action, outcome, request_id,
                                  correlation_id, occurred_at, metadata)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
        """,
        (event.id, event.actor_id, event.organization_id, event.case_id, event.action.value,
         event.outcome.value, event.request_id, event.correlation_id, event.timestamp,
         json.dumps(safe_metadata(event.metadata))),
    )
    conn.commit()


def record(conn: Connection, *, actor_id, organization_id, action: AuditAction, outcome: AuditOutcome,
           case_id=None, correlation_id=None, request_id: Optional[str] = None,
           metadata: Optional[Dict[str, Any]] = None) -> bool:
    """Best-effort append. Returns False (and logs) if it could not be written."""
    actor, org = as_uuid(actor_id), as_uuid(organization_id)
    if actor is None or org is None:
        log.warning("audit skipped: no actor/organization for %s", action.value)
        return False
    try:
        event = AuditEvent(actor_id=actor, organization_id=org, case_id=as_uuid(case_id), action=action,
                           outcome=outcome, request_id=request_id, correlation_id=as_uuid(correlation_id),
                           metadata=safe_metadata(metadata or {}))
        write_event(conn, event)
        return True
    except Exception:  # noqa: BLE001 - auditing must not break the request
        log.exception("audit write failed for %s", action.value)
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001
            pass
        return False


def denied(conn: Connection, *, actor_id, organization_id, reason: str, case_id=None,
           correlation_id=None, path: Optional[str] = None, **extra: Any) -> bool:
    meta = {"reason": reason, **({"path": path} if path else {}), **extra}
    return record(conn, actor_id=actor_id, organization_id=organization_id, action=AuditAction.ACCESS_DENIED,
                  outcome=AuditOutcome.DENIED, case_id=case_id, correlation_id=correlation_id, metadata=meta)
