"""Authorization contracts.

Security invariant (PDF v1.0, SRS FR-SEC-01/02, FR-RAG-07):
`case_id` is NEVER proof of access. A case retrieval filter is valid only when
it carries an explicit list of authorized document IDs or document-version IDs,
or when the backend has verified case membership out-of-band.
"""

from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import RetrievalPolicy
from app.shared.schemas.common import BaseSchema


class AuthorizedDocumentVersion(BaseSchema):
    document_id: UUID
    document_version_id: UUID


class AuthContext(BaseSchema):
    organization_id: UUID
    case_id: Optional[UUID] = None
    user_id: UUID
    authorized_document_versions: List[AuthorizedDocumentVersion] = Field(default_factory=list)
    authorized_document_ids: List[UUID] = Field(default_factory=list)
    permissions: List[str] = Field(default_factory=list)
    issued_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime
    issuer: str = "node-backend"
    signature: str = Field(min_length=1)
    signature_algorithm: str = "Ed25519"
    case_membership_verified: bool = False

    @model_validator(mode="after")
    def validate_context(self) -> "AuthContext":
        if self.expires_at <= self.issued_at:
            raise ValueError("expires_at must be after issued_at")
        if self.expires_at <= datetime.now(timezone.utc):
            raise ValueError("Authorization context has expired")
        if self.case_id is not None and not self.case_membership_verified:
            raise ValueError(
                "case_id requires case_membership_verified=True; the backend must verify CaseMembers"
            )
        return self

    def authorized_version_ids(self) -> List[UUID]:
        return [item.document_version_id for item in self.authorized_document_versions]


class RetrievalAuthFilter(BaseSchema):
    organization_id: UUID
    case_id: Optional[UUID] = None
    authorized_version_ids: List[UUID] = Field(default_factory=list)
    authorized_document_ids: List[UUID] = Field(default_factory=list)
    current_versions_only: bool = True
    policy: RetrievalPolicy = RetrievalPolicy.AUTHORIZED_ONLY

    def is_empty(self) -> bool:
        """Return True when the filter cannot authorize a case retrieval.

        A `case_id` alone is intentionally NOT enough. For the legal corpus
        (`APPROVED_SOURCES_ONLY`) no case-scoped list is required.
        """
        if self.policy == RetrievalPolicy.APPROVED_SOURCES_ONLY:
            return False
        return not self.authorized_version_ids and not self.authorized_document_ids

    def validate_not_empty(self) -> None:
        if self.is_empty():
            raise ValueError(
                "Authorization filter is empty: case_id alone is not authorization. "
                "Provide authorized_version_ids or authorized_document_ids."
            )

    def allows(self, document_id: UUID, version_id: UUID) -> bool:
        if self.policy == RetrievalPolicy.APPROVED_SOURCES_ONLY:
            return True
        return version_id in self.authorized_version_ids or document_id in self.authorized_document_ids

    @model_validator(mode="after")
    def validate_policy_scope(self) -> "RetrievalAuthFilter":
        if self.policy == RetrievalPolicy.AUTHORIZED_ONLY and self.case_id is None:
            # A case-scoped filter without a case is almost always a bug.
            # Legal RAG must use APPROVED_SOURCES_ONLY explicitly.
            raise ValueError("AUTHORIZED_ONLY filter requires case_id")
        return self
