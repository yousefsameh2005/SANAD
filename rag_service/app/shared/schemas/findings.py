"""Consistency findings and analysis runs.

Severity, workflow status and review status are three separate axes:
- severity: HIGH / MEDIUM / LOW
- status: ACTIVE / STALE / RESOLVED / DISMISSED
- review_status: UNREVIEWED / CONFIRMED / DISMISSED / FOLLOW_UP

Every finding is traceable to a case, an analysis run, a rule and its version,
and at least one evidence reference.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import (
    FindingReviewStatus,
    FindingSeverity,
    FindingStatus,
    FindingType,
    ProcessingStatus,
)
from app.shared.schemas.common import BaseSchema, IDMixin, TimestampMixin
from app.shared.schemas.evidence import EvidenceReference


class AnalysisRun(IDMixin):
    organization_id: UUID
    case_id: UUID
    status: ProcessingStatus = ProcessingStatus.PENDING
    rules_version: str = Field(min_length=1)
    input_snapshot_hash: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_by: Optional[UUID] = None


class Finding(IDMixin):
    organization_id: UUID
    case_id: UUID
    analysis_run_id: UUID

    finding_type: FindingType
    severity: FindingSeverity
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)

    status: FindingStatus = FindingStatus.ACTIVE
    review_status: FindingReviewStatus = FindingReviewStatus.UNREVIEWED

    confidence: float = Field(ge=0.0, le=1.0)
    rule_id: str = Field(min_length=1)
    rule_version: str = Field(min_length=1)

    affected_entity_ids: List[UUID] = Field(default_factory=list)
    evidence_references: List[EvidenceReference] = Field(min_length=1)

    resolution_notes: Optional[str] = None
    reviewed_by: Optional[UUID] = None
    reviewed_at: Optional[datetime] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_finding(self) -> "Finding":
        if self.review_status in (FindingReviewStatus.CONFIRMED, FindingReviewStatus.DISMISSED):
            if self.reviewed_by is None or self.reviewed_at is None:
                raise ValueError("confirmed/dismissed findings require reviewed_by and reviewed_at")
        return self


class VerificationResult(BaseSchema):
    findings: List[Finding] = Field(default_factory=list)
    verified_entity_ids: List[UUID] = Field(default_factory=list)
    flagged_entity_ids: List[UUID] = Field(default_factory=list)
    summary: Dict[str, int] = Field(default_factory=dict)
    rules_version: str = Field(min_length=1)
    processing_duration_ms: int = Field(default=0, ge=0)
