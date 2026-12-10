"""Evidence and provenance.

Every extracted entity, finding and cited answer must be traceable to a source
document version, page, and either a normalized bbox or a precise text span.
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import EvidenceType, HighlightStatus, OffsetBasis
from app.shared.schemas.common import BaseSchema, IDMixin
from app.shared.schemas.documents import BBox, TextSpan


class SourceLocation(BaseSchema):
    document_id: UUID
    version_id: UUID
    page_number: int = Field(ge=1)
    block_id: Optional[str] = None
    chunk_id: Optional[UUID] = None
    text_span: Optional[TextSpan] = None
    bbox: Optional[BBox] = None
    highlight_status: HighlightStatus = HighlightStatus.UNAVAILABLE

    @model_validator(mode="after")
    def validate_highlight(self) -> "SourceLocation":
        if self.highlight_status == HighlightStatus.AVAILABLE:
            if self.bbox is None and self.text_span is None:
                raise ValueError("AVAILABLE highlight requires bbox or text_span")
        if self.highlight_status == HighlightStatus.BLOCK_LEVEL and self.block_id is None:
            raise ValueError("BLOCK_LEVEL highlight requires block_id")
        if self.text_span is not None and self.text_span.offset_basis == OffsetBasis.CHUNK_RAW_TEXT:
            if self.chunk_id is None:
                raise ValueError("CHUNK_RAW_TEXT offsets require chunk_id")
        return self


class ExtractionProvenance(BaseSchema):
    extractor_module: str = Field(min_length=1)
    extractor_version: str = Field(min_length=1)
    processing_run_id: Optional[UUID] = None
    model_used: Optional[str] = None
    prompt_hash: Optional[str] = None
    confidence_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    processing_duration_ms: int = Field(default=0, ge=0)
    processed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class EvidenceBase(BaseSchema):
    evidence_type: EvidenceType
    source_location: SourceLocation
    extraction_provenance: ExtractionProvenance
    associated_entity_id: Optional[UUID] = None
    associated_finding_id: Optional[UUID] = None
    associated_chat_message_id: Optional[UUID] = None


class Evidence(EvidenceBase, IDMixin):
    pass


class EvidenceReference(BaseSchema):
    evidence_id: UUID
    source_location: SourceLocation
