"""Human approval of extracted facts and the resulting re-index work.

Approval is the gate that unlocks downstream consistency analysis and Case RAG
indexing. Correcting a verified fact must mark dependent findings/answers
STALE; the response therefore returns the affected finding IDs.
"""

from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import ApprovalAction, FactState, ProcessingStatus
from app.shared.schemas.auth import AuthContext
from app.shared.schemas.common import ContractSchema


class FactApproval(ContractSchema):
    entity_id: UUID
    action: ApprovalAction
    reviewer_id: UUID
    reviewer_role: str = Field(min_length=1)
    notes: Optional[str] = None
    corrected_value: Optional[str] = None
    corrected_normalized_value: Optional[str] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_correction(self) -> "FactApproval":
        if self.action == ApprovalAction.CORRECTED and not self.corrected_value:
            raise ValueError("CORRECTED action requires corrected_value")
        return self


class FactUpdateRequest(ContractSchema):
    job_id: UUID
    organization_id: UUID
    case_id: UUID
    approvals: List[FactApproval] = Field(min_length=1)
    auth_context: AuthContext

    @model_validator(mode="after")
    def validate_scope(self) -> "FactUpdateRequest":
        if self.auth_context.organization_id != self.organization_id:
            raise ValueError("auth_context.organization_id must match request.organization_id")
        if self.auth_context.case_id != self.case_id:
            raise ValueError("auth_context.case_id must match request.case_id")
        if not self.auth_context.case_membership_verified:
            raise ValueError("fact approval requires case_membership_verified=True")
        return self


class FactUpdateResult(ContractSchema):
    updated_entity_count: int = Field(ge=0)
    reindexed_chunk_count: int = Field(ge=0)
    removed_chunk_count: int = Field(ge=0)
    stale_finding_ids: List[UUID] = Field(default_factory=list)
    processing_status: ProcessingStatus


class FactStateTransition(ContractSchema):
    entity_id: UUID
    previous_state: FactState
    new_state: FactState
    changed_by: UUID
    changed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reason: Optional[str] = None

    @model_validator(mode="after")
    def validate_transition(self) -> "FactStateTransition":
        if self.previous_state == self.new_state:
            raise ValueError("state transition must change the state")
        return self
