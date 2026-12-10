"""Unified assistant contracts.

One chatbot, three internal routes (CASE, LEGAL, HYBRID) plus AUTO. A hybrid
answer is never flattened into one opaque string: each part keeps its own
scope, status, citations and retrieval metadata so the UI can show the lawyer
what came from the case and what came from the statute.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import (
    AbstentionCode,
    AnswerSegmentKind,
    AnswerPartStatus,
    AnswerStatus,
    AssistantMode,
    RagType,
    RetrievalPolicy,
    RouterOutcome,
)
from app.shared.schemas.auth import AuthContext
from app.shared.schemas.citations import CitationResolution
from app.shared.schemas.common import ContractSchema
from app.shared.schemas.member4 import RetrievalMetadata


class RoutingMetadata(ContractSchema):
    outcome: RouterOutcome
    confidence: float = Field(ge=0.0, le=1.0)
    legal_keywords_matched: List[str] = Field(default_factory=list)
    case_keywords_matched: List[str] = Field(default_factory=list)
    selected_rags: List[RagType] = Field(default_factory=list)
    reasoning: str = Field(min_length=1)


class AnswerSegment(ContractSchema):
    """One ordered piece of an answer (MD §7.2).

    ``citation_index`` points into the part's citations, counted as
    ``legal_citations`` first, then ``case_citations``.
    """

    kind: AnswerSegmentKind
    text: str = Field(min_length=1)
    citation_index: Optional[int] = Field(default=None, ge=0)


class AnswerPart(ContractSchema):
    source_scope: RagType
    answer: str = Field(min_length=1)
    status: AnswerPartStatus
    segments: List[AnswerSegment] = Field(min_length=1)
    citations: CitationResolution = Field(default_factory=CitationResolution)
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    retrieval_metadata: Optional[RetrievalMetadata] = None
    abstention_code: Optional[AbstentionCode] = None
    abstention_reason: Optional[str] = None

    @model_validator(mode="after")
    def validate_part(self) -> "AnswerPart":
        total = len(self.citations.legal_citations) + len(self.citations.case_citations)
        if self.status in (AnswerPartStatus.ABSTAINED, AnswerPartStatus.INSUFFICIENT_EVIDENCE):
            if not self.abstention_code or not self.abstention_reason:
                raise ValueError("abstained/insufficient part requires abstention_code and abstention_reason")
        if self.status == AnswerPartStatus.ANSWERED:
            if total == 0:
                raise ValueError("answered part requires at least one citation")
            if not any(seg.kind == AnswerSegmentKind.GENERATED for seg in self.segments):
                raise ValueError("answered part requires at least one GENERATED segment")
        if (
            self.abstention_code == AbstentionCode.PARTIAL_TRACK_FAILURE
            and self.status == AnswerPartStatus.ANSWERED
        ):
            raise ValueError("PARTIAL_TRACK_FAILURE is only valid for a non-ANSWERED part")
        for seg in self.segments:
            if seg.kind == AnswerSegmentKind.QUOTED:
                if seg.citation_index is None or seg.citation_index >= total:
                    raise ValueError("QUOTED segment requires a valid citation_index")
            elif seg.citation_index is not None and seg.citation_index >= total:
                raise ValueError("citation_index out of range")
        return self


class AssistantRequest(ContractSchema):
    organization_id: UUID
    user_id: UUID
    case_id: Optional[UUID] = None
    conversation_id: Optional[UUID] = None
    question: str = Field(min_length=1)
    mode: AssistantMode = AssistantMode.AUTO
    auth_context: AuthContext
    retrieval_policy: RetrievalPolicy = RetrievalPolicy.AUTHORIZED_ONLY
    current_versions_only: bool = True
    top_k: int = Field(default=10, ge=1, le=50)
    min_relevance_score: float = Field(default=0.7, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_scope(self) -> "AssistantRequest":
        if self.auth_context.organization_id != self.organization_id:
            raise ValueError("auth_context.organization_id must match request.organization_id")
        if self.auth_context.user_id != self.user_id:
            raise ValueError("auth_context.user_id must match request.user_id")
        if self.mode in (AssistantMode.CASE, AssistantMode.HYBRID) and self.case_id is None:
            raise ValueError("CASE/HYBRID mode requires case_id")
        if self.case_id is not None and self.auth_context.case_id != self.case_id:
            raise ValueError("auth_context.case_id must match request.case_id")
        if self.case_id is not None and not self.auth_context.case_membership_verified:
            raise ValueError("case chat requires case_membership_verified=True")
        if self.mode == AssistantMode.LEGAL and self.case_id is not None:
            raise ValueError("LEGAL mode must not be scoped to a case")
        return self


class AssistantResponse(ContractSchema):
    conversation_id: UUID
    message_id: UUID
    answer: str = Field(min_length=1)
    status: AnswerStatus
    answer_parts: List[AnswerPart] = Field(min_length=1)
    rag_used: List[RagType] = Field(default_factory=list)
    citations: CitationResolution = Field(default_factory=CitationResolution)
    retrieval_metadata: List[RetrievalMetadata] = Field(default_factory=list)
    routing_metadata: RoutingMetadata
    abstention_code: Optional[AbstentionCode] = None
    abstention_reason: Optional[str] = None
    model_info: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_status(self) -> "AssistantResponse":
        answered = [part for part in self.answer_parts if part.status == AnswerPartStatus.ANSWERED]
        unanswered = [part for part in self.answer_parts if part.status != AnswerPartStatus.ANSWERED]

        if self.status == AnswerStatus.ANSWERED and not answered:
            raise ValueError("ANSWERED response requires at least one ANSWERED part")
        if self.status == AnswerStatus.PARTIAL:
            if not answered or not unanswered:
                raise ValueError("PARTIAL response requires both answered and unanswered parts")
        else:
            if any(p.abstention_code == AbstentionCode.PARTIAL_TRACK_FAILURE for p in self.answer_parts):
                raise ValueError("PARTIAL_TRACK_FAILURE is only valid in a PARTIAL response")
        if self.status in (AnswerStatus.ABSTAINED, AnswerStatus.INSUFFICIENT_EVIDENCE):
            if answered:
                raise ValueError("abstained response cannot contain an ANSWERED part")
            if not self.abstention_reason or not self.abstention_code:
                raise ValueError("abstained response requires abstention_code and abstention_reason")
        if self.status == AnswerStatus.FAILED and not self.abstention_reason:
            raise ValueError("failed response requires an error reason")
        return self
