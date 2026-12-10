"""Citations for both RAG tracks.

A legal citation must identify the law, article and corpus version. A case
citation must identify the document version, page and exact source location so
the frontend can open PDF.js and highlight the right box.
"""

from datetime import datetime, timezone
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import CitationSourceType, HighlightStatus
from app.shared.schemas.common import BaseSchema
from app.shared.schemas.documents import BBox, DocumentChunkReference
from app.shared.schemas.evidence import SourceLocation


class LegalCitation(BaseSchema):
    citation_id: UUID
    source_id: UUID
    source_type: CitationSourceType = CitationSourceType.LEGAL_SOURCE
    law_name: str = Field(min_length=1)
    law_number: str = Field(min_length=1)
    law_year: int = Field(ge=1800, le=2200)
    article_number: str = Field(min_length=1)
    corpus_version: str = Field(min_length=1)
    quoted_text: str = Field(min_length=1)
    source_reference: str = Field(min_length=1)
    source_url: Optional[str] = None
    official_pdf_page: Optional[int] = Field(default=None, ge=1)
    chunk_reference: DocumentChunkReference
    bbox: Optional[BBox] = None
    relevance_score: float = Field(ge=0.0, le=1.0)
    retrieval_timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_source(self) -> "LegalCitation":
        if not self.source_reference and not self.source_url:
            raise ValueError("legal citation requires source_reference or source_url")
        return self


class CaseCitation(BaseSchema):
    citation_id: UUID
    source_type: CitationSourceType = CitationSourceType.CASE_DOCUMENT
    document_id: UUID
    version_id: UUID
    document_name: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    evidence_id: Optional[UUID] = None
    chunk_id: Optional[UUID] = None
    quoted_text: str = Field(min_length=1)
    source_location: SourceLocation
    chunk_reference: DocumentChunkReference
    bbox: Optional[BBox] = None
    highlight_status: HighlightStatus = HighlightStatus.UNAVAILABLE
    relevance_score: float = Field(ge=0.0, le=1.0)
    retrieval_timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_references(self) -> "CaseCitation":
        if self.chunk_reference.document_id != self.document_id:
            raise ValueError("chunk_reference.document_id must match citation.document_id")
        if self.chunk_reference.version_id != self.version_id:
            raise ValueError("chunk_reference.version_id must match citation.version_id")
        if self.source_location.document_id != self.document_id:
            raise ValueError("source_location.document_id must match citation.document_id")
        if self.source_location.version_id != self.version_id:
            raise ValueError("source_location.version_id must match citation.version_id")
        return self


class CitationResolution(BaseSchema):
    legal_citations: List[LegalCitation] = Field(default_factory=list)
    case_citations: List[CaseCitation] = Field(default_factory=list)
    unresolved_claims: List[str] = Field(default_factory=list)
    citation_coverage_ratio: float = Field(default=0.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_coverage(self) -> "CitationResolution":
        if not self.legal_citations and not self.case_citations and self.citation_coverage_ratio > 0:
            raise ValueError("citation_coverage_ratio must be 0 when there are no citations")
        return self


class CitationVerificationResult(BaseSchema):
    citation_id: UUID
    verified: bool = False
    source_quoted_text: Optional[str] = None
    match_type: Literal["exact", "fuzzy", "not_found"] = "not_found"
    discrepancy_details: Optional[str] = None

    @model_validator(mode="after")
    def validate_verification(self) -> "CitationVerificationResult":
        if self.verified and self.match_type == "not_found":
            raise ValueError("verified citation cannot have match_type=not_found")
        if self.verified and not self.source_quoted_text:
            raise ValueError("verified citation requires source_quoted_text")
        return self
