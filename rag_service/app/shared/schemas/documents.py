"""Documents, pages, text blocks, chunks and source locations.

The PDF v1.0 contract requires:
- six legal document types + UNKNOWN
- a normalized bbox (0..1, top-left origin)
- a text span with an explicit offset basis
- a highlight status that can say "cannot highlight" instead of inventing a box
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import (
    CoordinateSystem,
    CorpusType,
    DocumentLifecycleStatus,
    DocumentMetadataKind,
    HighlightStatus,
    IndexStatus,
    LegalDocumentType,
    OffsetBasis,
    ProcessingStatus,
    ProcessingTier,
)
from app.shared.schemas.common import BaseSchema, IDMixin, TimestampMixin


class BBox(BaseSchema):
    """Normalized bounding box. Origin is top-left, values are 0..1."""

    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    width: float = Field(gt=0.0, le=1.0)
    height: float = Field(gt=0.0, le=1.0)
    coordinate_system: CoordinateSystem = CoordinateSystem.NORMALIZED_TOP_LEFT

    @model_validator(mode="after")
    def validate_bounds(self) -> "BBox":
        if self.x + self.width > 1.000001:
            raise ValueError("bbox.x + bbox.width must be <= 1.0")
        if self.y + self.height > 1.000001:
            raise ValueError("bbox.y + bbox.height must be <= 1.0")
        return self


class TextSpan(BaseSchema):
    """Character span inside a known text container.

    `offset_basis` is mandatory: offsets against the page, the block and the
    chunk are different numbers and must never be mixed.
    """

    start: int = Field(ge=0)
    end: int = Field(gt=0)
    quoted_text: str = Field(min_length=1)
    offset_basis: OffsetBasis

    @model_validator(mode="after")
    def validate_span(self) -> "TextSpan":
        if self.end <= self.start:
            raise ValueError("text_span.end must be greater than text_span.start")
        return self


class DocumentMetadata(BaseSchema):
    """One metadata object with a discriminator.

    Keeping a single object (instead of an untagged union) makes JSON Schema
    and OpenAPI generation deterministic for the Backend and Frontend.
    """

    kind: DocumentMetadataKind

    # Legal-source fields
    law_name: Optional[str] = None
    law_number: Optional[str] = None
    law_year: Optional[int] = Field(default=None, ge=1800, le=2200)
    article_number: Optional[str] = None
    chapter: Optional[str] = None
    section: Optional[str] = None
    corpus_version: Optional[str] = None
    source_reference: Optional[str] = None
    official_gazette_number: Optional[str] = None
    official_gazette_date: Optional[datetime] = None
    effective_date: Optional[datetime] = None
    amendment_info: Optional[str] = None
    source_url: Optional[str] = None

    # Case-document fields
    original_file_name: Optional[str] = None
    file_format: Optional[str] = None
    file_size_bytes: Optional[int] = Field(default=None, ge=0, le=50 * 1024 * 1024)
    page_count: Optional[int] = Field(default=None, ge=0)
    upload_timestamp: Optional[datetime] = None
    uploader_user_id: Optional[UUID] = None
    mime_type: Optional[str] = None
    checksum_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)

    @model_validator(mode="after")
    def validate_required_fields(self) -> "DocumentMetadata":
        if self.kind == DocumentMetadataKind.LEGAL_SOURCE:
            missing = [
                name
                for name in ("law_name", "law_number", "law_year", "corpus_version", "source_reference")
                if getattr(self, name) in (None, "")
            ]
            if missing:
                raise ValueError(f"Legal source metadata missing: {', '.join(missing)}")
        if self.kind == DocumentMetadataKind.CASE_DOCUMENT:
            missing = [
                name
                for name in (
                    "original_file_name",
                    "file_format",
                    "file_size_bytes",
                    "page_count",
                    "uploader_user_id",
                    "mime_type",
                    "checksum_sha256",
                )
                if getattr(self, name) in (None, "")
            ]
            if missing:
                raise ValueError(f"Case document metadata missing: {', '.join(missing)}")
        return self


class Document(IDMixin):
    organization_id: UUID
    case_id: Optional[UUID] = None
    corpus_type: CorpusType
    legal_document_type: Optional[LegalDocumentType] = None
    classification_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    processing_tier: Optional[ProcessingTier] = None
    file_name: str = Field(min_length=1)
    file_format: str = Field(min_length=1)
    metadata: DocumentMetadata
    lifecycle_status: DocumentLifecycleStatus = DocumentLifecycleStatus.RECEIVED
    current_version_id: Optional[UUID] = None

    @model_validator(mode="after")
    def validate_corpus_scope(self) -> "Document":
        if self.corpus_type == CorpusType.CASE and self.case_id is None:
            raise ValueError("CASE documents require case_id")
        if self.corpus_type == CorpusType.LEGAL and self.case_id is not None:
            raise ValueError("LEGAL documents must not belong to a case")
        if self.legal_document_type is not None and self.classification_confidence is None:
            raise ValueError("classification_confidence is required when legal_document_type is set")
        return self


class DocumentVersion(IDMixin):
    document_id: UUID
    version_number: int = Field(ge=1)
    content_hash: str = Field(min_length=1)
    page_count: int = Field(ge=0)
    processing_status: ProcessingStatus = ProcessingStatus.PENDING
    processing_error: Optional[str] = None
    is_current: bool = True
    pipeline_version: Optional[str] = None


class DocumentPage(IDMixin):
    version_id: UUID
    document_id: UUID
    page_number: int = Field(ge=1)
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    text: str = ""
    raw_text: str = ""
    language: str = "ar"
    quality_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    requires_ocr: bool = False


class TextBlock(IDMixin):
    page_id: UUID
    version_id: UUID
    document_id: UUID
    block_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    raw_text: str = ""
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: Optional[BBox] = None
    reading_order: int = Field(default=0, ge=0)
    start_char: Optional[int] = Field(default=None, ge=0)
    end_char: Optional[int] = Field(default=None, gt=0)
    offset_basis: OffsetBasis = OffsetBasis.BLOCK_RAW_TEXT

    @model_validator(mode="after")
    def validate_offsets(self) -> "TextBlock":
        if (self.start_char is None) != (self.end_char is None):
            raise ValueError("start_char and end_char must be provided together")
        if self.start_char is not None and self.end_char is not None:
            if self.end_char <= self.start_char:
                raise ValueError("end_char must be greater than start_char")
        return self


class DocumentChunk(IDMixin):
    version_id: UUID
    document_id: UUID
    chunk_index: int = Field(ge=0)
    content: str = Field(min_length=1)
    token_count: int = Field(ge=0)
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    start_char_offset: int = Field(ge=0)
    end_char_offset: int = Field(gt=0)
    offset_basis: OffsetBasis = OffsetBasis.PAGE_RAW_TEXT
    block_ids: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    index_status: IndexStatus = IndexStatus.PENDING
    embedding_model: Optional[str] = None

    @model_validator(mode="after")
    def validate_chunk(self) -> "DocumentChunk":
        if self.page_end < self.page_start:
            raise ValueError("page_end must be >= page_start")
        if self.end_char_offset <= self.start_char_offset:
            raise ValueError("end_char_offset must be greater than start_char_offset")
        return self


class DocumentChunkReference(BaseSchema):
    chunk_id: UUID
    version_id: UUID
    document_id: UUID
    page_number: int = Field(ge=1)
    start_char_offset: int = Field(ge=0)
    end_char_offset: int = Field(gt=0)
    offset_basis: OffsetBasis = OffsetBasis.PAGE_RAW_TEXT
    bbox: Optional[BBox] = None
    highlight_status: HighlightStatus = HighlightStatus.UNAVAILABLE

    @model_validator(mode="after")
    def validate_reference(self) -> "DocumentChunkReference":
        if self.end_char_offset <= self.start_char_offset:
            raise ValueError("end_char_offset must be greater than start_char_offset")
        if self.highlight_status == HighlightStatus.AVAILABLE and self.bbox is None:
            raise ValueError("AVAILABLE highlight requires bbox")
        return self
