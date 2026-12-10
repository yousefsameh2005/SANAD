"""Closed permission set and a strict AuthContext (unified schema 4.7, 5.1, F-02).

``AuthContext.permissions`` in ``auth.py`` is an unconstrained ``List[str]`` and
is left unchanged on purpose. ``StrictAuthContext`` is the same contract with
``permissions: List[Permission]``: unknown strings are rejected, and the wire
format is identical for every valid value, so a signer or client that sends valid
permissions works with both. New code that needs enforcement should use it.
"""

from __future__ import annotations

from typing import Dict, FrozenSet, List

from pydantic import Field

from app.shared.enums.statuses import FirmRole, Permission
from app.shared.schemas.auth import AuthContext

ALL_PERMISSIONS: FrozenSet[Permission] = frozenset(Permission)

# Upper bound per firm role from the section 5.1 matrix. Every entry still
# requires the user to be assigned to the case ("if assigned") and CASE_ASSIGN
# for a lawyer is "as delegated": the backend resolves both. Platform admins
# never get case permissions.
_ASSISTANT = frozenset({
    Permission.CASE_VIEW, Permission.DOCUMENT_UPLOAD, Permission.DOCUMENT_VIEW,
    Permission.DOCUMENT_DOWNLOAD, Permission.ENTITY_REVIEW_PRELIMINARY,
    Permission.CHAT_QUERY, Permission.REDACTION_GENERATE,
})
FIRM_ROLE_CEILING: Dict[FirmRole, FrozenSet[Permission]] = {
    FirmRole.FIRM_ADMIN: ALL_PERMISSIONS,
    FirmRole.LAWYER: ALL_PERMISSIONS,
    FirmRole.ASSISTANT: _ASSISTANT,
}


def permissions_ceiling(role: FirmRole) -> FrozenSet[Permission]:
    return FIRM_ROLE_CEILING.get(role, frozenset())


def exceeds_ceiling(role: FirmRole, permissions: List[Permission]) -> List[Permission]:
    """Permissions in the list that the role can never hold."""
    allowed = permissions_ceiling(role)
    return [p for p in permissions if p not in allowed]


class StrictAuthContext(AuthContext):
    permissions: List[Permission] = Field(default_factory=list)
