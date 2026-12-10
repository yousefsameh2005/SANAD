"""Member 1 — Document Intelligence contracts.

Input: a file reference (never a large binary inside JSON).
Output: classified document, pages, text blocks with bbox, chunks, quality.

The output MUST carry `document_type`, `classification_confidence` and
`processing_tier`; these were missing from the old final proposal and broke
the whole downstream pipeline.
"""

from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import (
    LegalDocumentType,
    OffsetBasis,
    ProcessingStatus,
    ProcessingTier,
)
from app.shared.schemas.common import ContractSchema, ErrorDetail
from app.shared.schemas.documents import BBox, DocumentChunk


class TextBlockOutput(ContractSchema):
    block_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    raw_text: str = ""
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: Optional[BBox] = None
    reading_order: int = Field(default=0, ge=0)
    start_char: Optional[int] = Field(default=None, ge=0)
    end_char: Optional[int] = Field(default=None, gt=0)
    offset_basis: OffsetBasis = OffsetBasis.BLOCK_RAW_TEXT


class PageOutput(ContractSchema):
    page_number: int = Field(ge=1)
    page_width: float = Field(gt=0)
    page_height: float = Field(gt=0)
    text: str = ""
    blocks: List[TextBlockOutput] = Field(default_factory=list)
    quality_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    requires_ocr: bool = False


class Member1Input(ContractSchema):
    document_id: UUID
    document_version_id: UUID
    organization_id: UUID
    case_id: Optional[UUID] = None
    processing_run_id: UUID
    file_reference: str = Field(min_length=1)
    original_filename: Optional[str] = None
    expected_document_type: Optional[LegalDocumentType] = None


class Member1Output(ContractSchema):
    document_id: UUID
    version_id: UUID
    processing_run_id: UUID

    document_type: LegalDocumentType
    classification_confidence: float = Field(ge=0.0, le=1.0)
    processing_tier: ProcessingTier

    pages: List[PageOutput] = Field(default_factory=list)
    extracted_text: str = ""
    page_texts: List[str] = Field(default_factory=list)
    chunks: List[DocumentChunk] = Field(default_factory=list)

    metadata: Dict[str, Any] = Field(default_factory=dict)
    processing_status: ProcessingStatus = ProcessingStatus.PENDING
    warnings: List[str] = Field(default_factory=list)

    page_count: int = Field(default=0, ge=0)
    character_count: int = Field(default=0, ge=0)
    token_count: int = Field(default=0, ge=0)

    ocr_engine: Optional[str] = None
    pipeline_version: Optional[str] = None
    quality_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    requires_ocr: bool = False

    @model_validator(mode="after")
    def validate_output(self) -> "Member1Output":
        if self.processing_status == ProcessingStatus.COMPLETED and not self.pages:
            raise ValueError("completed M1 output must contain at least one page")
        if self.page_count != len(self.pages) and self.pages:
            raise ValueError("page_count must match len(pages)")
        if self.page_texts and len(self.page_texts) != len(self.pages):
            raise ValueError("page_texts must align with pages")
        return self


class Member1Result(ContractSchema):
    document_id: UUID
    version_id: UUID
    chunk_count: int = Field(ge=0)
    processing_status: ProcessingStatus


class Member1Error(ContractSchema):
    error: ErrorDetail
    partial_results: Optional[Member1Output] = None
