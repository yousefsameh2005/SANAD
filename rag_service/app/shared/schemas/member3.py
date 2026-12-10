"""Member 3 — Consistency Engine contracts.

Critical ordering (PDF v1.0 + SRS FR-HITL-03/05):
M2 extraction -> human review gate -> M3 consistency analysis.

M3 receives an explicit `review_snapshot` and must never treat PENDING data as
confirmed fact. This is the opposite of the old proposal, which ran M3 first
and auto-approved when no findings existed.
"""

from datetime import datetime, timezone
from typing import Dict, List, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import ProcessingStatus, ReviewStatus
from app.shared.schemas.common import ContractSchema, ErrorDetail
from app.shared.schemas.entities import ExtractedEntity
from app.shared.schemas.evidence import Evidence
from app.shared.schemas.findings import Finding


class ReviewSnapshot(ContractSchema):
    case_id: UUID
    analysis_run_id: UUID
    required_review_level: ReviewStatus
    verified_entity_ids: List[UUID] = Field(default_factory=list)
    snapshot_version: str = Field(default="1", min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: Optional[UUID] = None

    @model_validator(mode="after")
    def validate_level(self) -> "ReviewSnapshot":
        if self.required_review_level not in (
            ReviewStatus.PRELIMINARY_ACCEPTED,
            ReviewStatus.LAWYER_VERIFIED,
        ):
            raise ValueError(
                "required_review_level must be PRELIMINARY_ACCEPTED or LAWYER_VERIFIED"
            )
        return self


class CaseDocumentSnapshot(ContractSchema):
    document_id: UUID
    document_version_id: UUID
    entities: List[ExtractedEntity] = Field(default_factory=list)
    evidence: List[Evidence] = Field(default_factory=list)


class Member3Input(ContractSchema):
    organization_id: UUID
    case_id: UUID
    analysis_run_id: UUID
    documents: List[CaseDocumentSnapshot] = Field(default_factory=list)
    review_snapshot: ReviewSnapshot
    rules_version: Optional[str] = None

    @model_validator(mode="after")
    def validate_snapshot(self) -> "Member3Input":
        if self.review_snapshot.case_id != self.case_id:
            raise ValueError("review_snapshot.case_id must match input.case_id")
        if self.review_snapshot.analysis_run_id != self.analysis_run_id:
            raise ValueError("review_snapshot.analysis_run_id must match input.analysis_run_id")

        verified = set(self.review_snapshot.verified_entity_ids)
        for document in self.documents:
            for entity in document.entities:
                if entity.review_status in (ReviewStatus.PENDING, ReviewStatus.REJECTED):
                    raise ValueError(
                        f"entity {entity.id} is not reviewed; M3 must not run on PENDING data"
                    )
                if self.review_snapshot.required_review_level == ReviewStatus.LAWYER_VERIFIED:
                    if entity.review_status != ReviewStatus.LAWYER_VERIFIED:
                        raise ValueError(
                            f"entity {entity.id} is not LAWYER_VERIFIED but snapshot requires it"
                        )
                if verified and entity.id not in verified:
                    raise ValueError(
                        f"entity {entity.id} is not listed in review_snapshot.verified_entity_ids"
                    )
        return self


class Member3Output(ContractSchema):
    organization_id: UUID
    case_id: UUID
    analysis_run_id: UUID
    status: ProcessingStatus
    findings: List[Finding] = Field(default_factory=list)
    rules_version: str = Field(min_length=1)
    verified_entity_ids: List[UUID] = Field(default_factory=list)
    flagged_entity_ids: List[UUID] = Field(default_factory=list)
    summary: Dict[str, int] = Field(default_factory=dict)
    processing_duration_ms: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_findings(self) -> "Member3Output":
        for finding in self.findings:
            if finding.case_id != self.case_id:
                raise ValueError("finding.case_id must match output.case_id")
            if finding.analysis_run_id != self.analysis_run_id:
                raise ValueError("finding.analysis_run_id must match output.analysis_run_id")
        return self


class Member3Result(ContractSchema):
    case_id: UUID
    analysis_run_id: UUID
    finding_count: int = Field(ge=0)
    processing_status: ProcessingStatus


class Member3Error(ContractSchema):
    error: ErrorDetail
    partial_results: Optional[Member3Output] = None
