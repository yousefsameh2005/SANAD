"""Statutory deadline contracts (SRS FR-TIME-01/02).

A deadline is a proposal until an authorized lawyer confirms it. The proposal
must carry the rule citation/version, calculation inputs and uncertainty.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import (
    DeadlineAction,
    DeadlineVerificationStatus,
    ProcessingStatus,
)
from app.shared.schemas.auth import AuthContext
from app.shared.schemas.citations import LegalCitation
from app.shared.schemas.common import ContractSchema, IDMixin


class DeadlineRule(ContractSchema):
    rule_id: str = Field(min_length=1)
    rule_version: str = Field(min_length=1)
    jurisdiction: str = Field(default="EG", min_length=1)
    description: str = Field(min_length=1)
    calculation_method: str = Field(min_length=1)
    start_event: str = Field(min_length=1)
    days: int = Field(gt=0)
    source_citation: LegalCitation
    requires_lawyer_confirmation: bool = True


class DeadlineCandidate(IDMixin):
    organization_id: UUID
    case_id: UUID
    source_document_id: UUID
    source_version_id: UUID
    source_evidence_id: Optional[UUID] = None

    event_date: datetime
    deadline_date: datetime
    rule_id: str = Field(min_length=1)
    rule_version: str = Field(min_length=1)
    basis: str = Field(min_length=1)
    calculation_inputs: Dict[str, Any] = Field(default_factory=dict)
    uncertainty: Optional[str] = None

    verification_status: DeadlineVerificationStatus = DeadlineVerificationStatus.PROPOSED
    proposed_by: Optional[UUID] = None
    verified_by: Optional[UUID] = None
    verified_at: Optional[datetime] = None

    @model_validator(mode="after")
    def validate_candidate(self) -> "DeadlineCandidate":
        if self.deadline_date <= self.event_date:
            raise ValueError("deadline_date must be after event_date")
        if self.verification_status == DeadlineVerificationStatus.LAWYER_VERIFIED:
            if self.verified_by is None or self.verified_at is None:
                raise ValueError("verified deadline requires verified_by and verified_at")
        return self


class DeadlineExtractionRequest(ContractSchema):
    job_id: UUID
    organization_id: UUID
    case_id: UUID
    auth_context: AuthContext

    @model_validator(mode="after")
    def validate_scope(self) -> "DeadlineExtractionRequest":
        if self.auth_context.organization_id != self.organization_id:
            raise ValueError("auth_context.organization_id must match request.organization_id")
        if self.auth_context.case_id != self.case_id:
            raise ValueError("auth_context.case_id must match request.case_id")
        if not self.auth_context.case_membership_verified:
            raise ValueError("deadline extraction requires case_membership_verified=True")
        return self


class DeadlineExtractionResponse(ContractSchema):
    candidates: List[DeadlineCandidate] = Field(default_factory=list)
    processing_status: ProcessingStatus
    processing_duration_ms: int = Field(default=0, ge=0)


class DeadlineConfirmationRequest(ContractSchema):
    deadline_id: UUID
    action: DeadlineAction
    reviewer_id: UUID
    corrected_date: Optional[datetime] = None
    notes: Optional[str] = None
    auth_context: AuthContext

    @model_validator(mode="after")
    def validate_action(self) -> "DeadlineConfirmationRequest":
        if self.action == DeadlineAction.CORRECT and self.corrected_date is None:
            raise ValueError("CORRECT action requires corrected_date")
        return self


class DeadlineConfirmationResponse(ContractSchema):
    deadline_id: UUID
    verification_status: DeadlineVerificationStatus
    verified_by: Optional[UUID] = None
    verified_at: Optional[datetime] = Field(default_factory=lambda: datetime.now(timezone.utc))
