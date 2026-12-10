"""Extracted legal entities and the human review trail.

Design choice: `entity_type` describes *what the value is* (date, amount,
person name, clause...), while `field_key` describes *which legal field* it is
(seller_name, contract_date, penalty_clause...). `role` describes the party's
role. Mixing these three axes was the root of the old schema's ambiguity.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import (
    ApprovalAction,
    EntityRole,
    EntityType,
    EntityValueType,
    FactState,
    ReviewStatus,
)
from app.shared.schemas.common import BaseSchema, IDMixin, TimestampMixin
from app.shared.schemas.documents import BBox
from app.shared.schemas.evidence import EvidenceReference, ExtractionProvenance


class NormalizedValue(BaseSchema):
    original: str
    normalized: str
    normalization_method: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)


class ExtractedEntity(IDMixin):
    organization_id: UUID
    case_id: Optional[UUID] = None
    document_id: UUID
    version_id: UUID
    processing_run_id: UUID

    field_key: str = Field(min_length=1, max_length=120)
    entity_type: EntityType
    role: Optional[EntityRole] = None
    value_type: EntityValueType

    value: str = Field(min_length=1)
    raw_value: str = Field(min_length=1)
    normalized_value: Optional[NormalizedValue] = None
    date_precision: Optional[Literal["DAY", "MONTH", "YEAR"]] = None

    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus = ReviewStatus.PENDING
    state: FactState = FactState.EXTRACTED

    evidence_references: List[EvidenceReference] = Field(min_length=1)
    page_number: int = Field(ge=1)
    bbox: Optional[BBox] = None
    extraction_provenance: Optional[ExtractionProvenance] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_entity(self) -> "ExtractedEntity":
        if self.value_type == EntityValueType.DATE and self.date_precision is None:
            raise ValueError("date_precision is required for DATE entities")
        if self.state in (FactState.APPROVED, FactState.CORRECTED) and self.review_status == ReviewStatus.PENDING:
            raise ValueError("approved/corrected entities must have a non-pending review_status")
        if self.state == FactState.REVIEW_REQUIRED and self.review_status != ReviewStatus.PENDING:
            raise ValueError("REVIEW_REQUIRED entities must have review_status=PENDING")
        return self


class EntityReview(IDMixin):
    entity_id: UUID
    actor_id: UUID
    action: ApprovalAction
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    old_normalized_value: Optional[str] = None
    new_normalized_value: Optional[str] = None
    notes: Optional[str] = None


class EntityExtractionBatch(BaseSchema):
    entities: List[ExtractedEntity] = Field(default_factory=list)
    extraction_summary: Dict[str, int] = Field(default_factory=dict)
    processing_duration_ms: int = Field(default=0, ge=0)
