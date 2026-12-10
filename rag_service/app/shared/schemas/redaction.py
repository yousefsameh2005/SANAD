"""PII redaction contracts (SRS FR-PRIV-01/02).

The original file is immutable. Redaction produces a new flattened copy and
must be verified: the sensitive value must be irrecoverable from text, images
and metadata.
"""

from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import (
    ProcessingStatus,
    RedactionCategory,
    RedactionVerificationStatus,
)
from app.shared.schemas.auth import AuthContext
from app.shared.schemas.common import ContractSchema
from app.shared.schemas.documents import BBox


class RedactionRegion(ContractSchema):
    page_number: int = Field(ge=1)
    bbox: BBox
    category: RedactionCategory
    text_hash: Optional[str] = None
    text_length: Optional[int] = Field(default=None, ge=0)


class RedactionPreviewRequest(ContractSchema):
    organization_id: UUID
    case_id: UUID
    document_id: UUID
    version_id: UUID
    categories: List[RedactionCategory] = Field(min_length=1)
    auth_context: AuthContext

    @model_validator(mode="after")
    def validate_scope(self) -> "RedactionPreviewRequest":
        if self.auth_context.organization_id != self.organization_id:
            raise ValueError("auth_context.organization_id must match request.organization_id")
        if self.auth_context.case_id != self.case_id:
            raise ValueError("auth_context.case_id must match request.case_id")
        if not self.auth_context.case_membership_verified:
            raise ValueError("redaction requires case_membership_verified=True")
        return self


class RedactionPreviewResponse(ContractSchema):
    document_id: UUID
    version_id: UUID
    regions: List[RedactionRegion] = Field(default_factory=list)
    total_matches: int = Field(default=0, ge=0)


class RedactionRequest(ContractSchema):
    job_id: UUID
    organization_id: UUID
    case_id: UUID
    document_id: UUID
    version_id: UUID
    categories: List[RedactionCategory] = Field(min_length=1)
    auth_context: AuthContext
    output_file_name: Optional[str] = None

    @model_validator(mode="after")
    def validate_scope(self) -> "RedactionRequest":
        if self.auth_context.organization_id != self.organization_id:
            raise ValueError("auth_context.organization_id must match request.organization_id")
        if self.auth_context.case_id != self.case_id:
            raise ValueError("auth_context.case_id must match request.case_id")
        if not self.auth_context.case_membership_verified:
            raise ValueError("redaction requires case_membership_verified=True")
        return self


class RedactionVerification(ContractSchema):
    passed: bool
    leaks_found: List[str] = Field(default_factory=list)
    method: str = Field(min_length=1)
    verified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_verification(self) -> "RedactionVerification":
        if self.passed and self.leaks_found:
            raise ValueError("passed verification cannot contain leaks")
        if not self.passed and not self.leaks_found:
            raise ValueError("failed verification must describe at least one leak")
        return self


class RedactionResponse(ContractSchema):
    redacted_document_id: UUID
    redacted_version_id: UUID
    redacted_file_reference: str = Field(min_length=1)
    redacted_region_count: int = Field(ge=0)
    verification: RedactionVerification
    verification_status: RedactionVerificationStatus
    processing_status: ProcessingStatus
    processing_duration_ms: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_status(self) -> "RedactionResponse":
        if self.verification_status == RedactionVerificationStatus.PASSED and not self.verification.passed:
            raise ValueError("PASSED status requires a passed verification")
        if self.verification_status == RedactionVerificationStatus.FAILED and self.verification.passed:
            raise ValueError("FAILED status requires a failed verification")
        return self
