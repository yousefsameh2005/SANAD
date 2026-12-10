"""Member 2 — Legal Extraction contracts.

Input: M1 output (pages + blocks + classification).
Output: entities + evidence, every entity linked to at least one evidence item.
"""

from typing import Dict, List, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import LegalDocumentType, ProcessingStatus
from app.shared.schemas.common import ContractSchema, ErrorDetail
from app.shared.schemas.entities import ExtractedEntity
from app.shared.schemas.evidence import Evidence
from app.shared.schemas.member1 import PageOutput


class Member2Input(ContractSchema):
    organization_id: UUID
    case_id: Optional[UUID] = None
    document_id: UUID
    version_id: UUID
    processing_run_id: UUID
    document_type: LegalDocumentType
    pages: List[PageOutput] = Field(default_factory=list)


class Member2Output(ContractSchema):
    document_id: UUID
    version_id: UUID
    processing_run_id: UUID
    document_type: LegalDocumentType
    entities: List[ExtractedEntity] = Field(default_factory=list)
    evidence: List[Evidence] = Field(default_factory=list)
    processing_status: ProcessingStatus = ProcessingStatus.PENDING
    warnings: List[str] = Field(default_factory=list)
    extraction_summary: Dict[str, int] = Field(default_factory=dict)
    processing_duration_ms: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_links(self) -> "Member2Output":
        evidence_ids = {item.id for item in self.evidence}
        for entity in self.entities:
            if entity.document_id != self.document_id:
                raise ValueError("entity.document_id must match output.document_id")
            if entity.version_id != self.version_id:
                raise ValueError("entity.version_id must match output.version_id")
            for reference in entity.evidence_references:
                if reference.evidence_id not in evidence_ids:
                    raise ValueError(
                        f"entity {entity.id} references unknown evidence {reference.evidence_id}"
                    )
        for item in self.evidence:
            if item.source_location.document_id != self.document_id:
                raise ValueError("evidence.document_id must match output.document_id")
            if item.source_location.version_id != self.version_id:
                raise ValueError("evidence.version_id must match output.version_id")
        return self


class Member2Result(ContractSchema):
    document_id: UUID
    version_id: UUID
    entity_count: int = Field(ge=0)
    evidence_count: int = Field(ge=0)
    processing_status: ProcessingStatus


class Member2Error(ContractSchema):
    error: ErrorDetail
    partial_results: Optional[Member2Output] = None
