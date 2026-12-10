"""Member 4 — Dual RAG contracts.

Case RAG ingestion must receive the actual chunks and page texts. Entities,
evidence and findings alone are not enough to build a vector index. The old
proposal omitted chunks and combined that with "no shared DB", which made Case
RAG impossible to implement.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import (
    FactState,
    FindingStatus,
    ProcessingStatus,
    RagType,
    ReviewStatus,
)
from app.shared.schemas.auth import AuthContext, AuthorizedDocumentVersion, RetrievalAuthFilter
from app.shared.schemas.citations import CitationResolution
from app.shared.schemas.common import ContractSchema
from app.shared.schemas.documents import DocumentChunk
from app.shared.schemas.entities import ExtractedEntity
from app.shared.schemas.evidence import Evidence
from app.shared.schemas.findings import Finding


class PageText(ContractSchema):
    document_id: UUID
    version_id: UUID
    page_number: int = Field(ge=1)
    text: str = ""
    raw_text: str = ""
    quality_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class LegalRAGIngestInput(ContractSchema):
    job_id: UUID
    source_file_path: str = Field(min_length=1)
    law_name: str = Field(min_length=1)
    law_number: str = Field(min_length=1)
    law_year: int = Field(ge=1800, le=2200)
    corpus_version: str = Field(min_length=1)
    source_reference: str = Field(min_length=1)
    approval_status: Literal["APPROVED", "PENDING_REVIEW"]
    official_gazette_number: Optional[str] = None
    official_gazette_date: Optional[datetime] = None
    effective_date: Optional[datetime] = None
    amendment_info: Optional[str] = None
    source_url: Optional[str] = None
    requested_by: Optional[UUID] = None


class LegalRAGIngestOutput(ContractSchema):
    legal_document_id: UUID
    version_id: UUID
    chunk_count: int = Field(ge=0)
    article_count: int = Field(ge=0)
    processing_status: ProcessingStatus
    processing_duration_ms: int = Field(default=0, ge=0)


class CaseRAGIngestInput(ContractSchema):
    job_id: UUID
    organization_id: UUID
    case_id: UUID

    chunks: List[DocumentChunk] = Field(min_length=1)
    page_texts: List[PageText] = Field(min_length=1)

    approved_entities: List[ExtractedEntity] = Field(default_factory=list)
    approved_evidence: List[Evidence] = Field(default_factory=list)
    verified_findings: List[Finding] = Field(default_factory=list)

    authorized_document_versions: List[AuthorizedDocumentVersion] = Field(min_length=1)
    auth_context: AuthContext

    @model_validator(mode="after")
    def validate_ingest(self) -> "CaseRAGIngestInput":
        if self.auth_context.organization_id != self.organization_id:
            raise ValueError("auth_context.organization_id must match input.organization_id")
        if self.auth_context.case_id != self.case_id:
            raise ValueError("auth_context.case_id must match input.case_id")
        if not self.auth_context.case_membership_verified:
            raise ValueError("auth_context.case_membership_verified must be True")

        allowed = {(item.document_id, item.document_version_id) for item in self.authorized_document_versions}
        auth_allowed = {
            (item.document_id, item.document_version_id)
            for item in self.auth_context.authorized_document_versions
        }
        if auth_allowed and not allowed.issubset(auth_allowed):
            raise ValueError("input authorized versions must be a subset of auth_context versions")

        for chunk in self.chunks:
            if (chunk.document_id, chunk.version_id) not in allowed:
                raise ValueError(f"chunk {chunk.id} belongs to an unauthorized document version")
        for page in self.page_texts:
            if (page.document_id, page.version_id) not in allowed:
                raise ValueError(f"page {page.page_number} belongs to an unauthorized document version")

        for entity in self.approved_entities:
            if entity.case_id != self.case_id:
                raise ValueError("approved entity belongs to another case")
            if entity.state not in (FactState.APPROVED, FactState.CORRECTED):
                raise ValueError("Case RAG accepts only APPROVED/CORRECTED entities")
            if entity.review_status not in (ReviewStatus.PRELIMINARY_ACCEPTED, ReviewStatus.LAWYER_VERIFIED):
                raise ValueError("approved entity must have a non-pending review_status")
            if (entity.document_id, entity.version_id) not in allowed:
                raise ValueError("approved entity belongs to an unauthorized document version")

        for evidence in self.approved_evidence:
            location = evidence.source_location
            if (location.document_id, location.version_id) not in allowed:
                raise ValueError("approved evidence belongs to an unauthorized document version")

        for finding in self.verified_findings:
            if finding.case_id != self.case_id:
                raise ValueError("verified finding belongs to another case")
            if finding.status == FindingStatus.STALE:
                raise ValueError("stale findings must not be indexed")

        return self


class CaseRAGIngestOutput(ContractSchema):
    case_document_count: int = Field(ge=0)
    chunk_count: int = Field(ge=0)
    entity_count: int = Field(ge=0)
    processing_status: ProcessingStatus
    processing_duration_ms: int = Field(default=0, ge=0)


class RetrievalMetadata(ContractSchema):
    rag_type: RagType
    query: str
    filters_applied: Dict[str, Any] = Field(default_factory=dict)
    total_candidates: int = Field(default=0, ge=0)
    retrieved_count: int = Field(default=0, ge=0)
    retrieval_time_ms: int = Field(default=0, ge=0)
    rerank_applied: bool = False
    min_relevance_score: float = Field(default=0.0, ge=0.0, le=1.0)


class RetrievalRequest(ContractSchema):
    query: str = Field(min_length=1)
    auth_filter: RetrievalAuthFilter
    top_k: int = Field(default=10, ge=1, le=50)
    min_relevance_score: float = Field(default=0.7, ge=0.0, le=1.0)
    enable_rerank: bool = False
    rag_type: RagType = RagType.LEGAL
    filters: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_filter(self) -> "RetrievalRequest":
        self.auth_filter.validate_not_empty()
        return self


class RetrievalResponse(ContractSchema):
    query: str
    citations: CitationResolution
    retrieval_metadata: RetrievalMetadata
    abstention: bool = False
    abstention_reason: Optional[str] = None
    processing_duration_ms: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_abstention(self) -> "RetrievalResponse":
        if self.abstention and not self.abstention_reason:
            raise ValueError("abstention requires abstention_reason")
        return self
