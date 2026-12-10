"""One entry point: AssistantRequest -> AssistantResponse.

authorize -> route -> (legal | case | both) -> compose parts -> validate.

A hybrid answer is never one blended string: each track keeps its own
``AnswerPart`` (scope, status, citations, retrieval metadata). The top-level
``answer`` only labels the parts so clients that show one string still tell
the sources apart; ``answer_parts`` is the source of truth.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional
from uuid import UUID, uuid4

from app.answer.case import CaseConfig, answer_case
from app.answer.citations import LegalSourceInfo
from app.answer.legal import LegalConfig, answer_legal
from app.llm.chat import ChatClient
from app.routing.router import RouteDecision, legalize_query, route
from app.shared.enums.statuses import (
    AbstentionCode,
    AnswerPartStatus,
    AnswerSegmentKind,
    AnswerStatus,
    RagType,
    RetrievalPolicy,
    RouterOutcome,
)
from app.shared.schemas.assistant import (
    AnswerPart,
    AnswerSegment,
    AssistantRequest,
    AssistantResponse,
)
from app.shared.schemas.auth import RetrievalAuthFilter
from app.shared.schemas.citations import CitationResolution

LABELS = {RagType.LEGAL: "الجانب القانوني", RagType.CASE: "مستندات القضية"}
PROCESSING_FAILED_TEXT = "تعذر توليد الإجابة. حاول مرة أخرى."
CROSS_CASE_TEXT = "هذا السؤال يخص قضية غير مصرح لك بالوصول إليها."
CLARIFY_REASON = "clarification required before any source is searched"


@dataclass
class Services:
    conn: object
    embedder: object
    chat: ChatClient
    infos: Dict[str, LegalSourceInfo]
    document_names: Mapping[UUID, str] = field(default_factory=dict)
    # Production reads APPROVED sources only; development corpora are PENDING_REVIEW.
    legal_approved_only: bool = True


def _simple_part(scope, status, code, text) -> AnswerPart:
    return AnswerPart(
        source_scope=scope,
        answer=text,
        status=status,
        segments=[AnswerSegment(kind=AnswerSegmentKind.GENERATED, text=text)],
        abstention_code=code,
        abstention_reason=text,
    )


def _auth_filter(request: AssistantRequest) -> RetrievalAuthFilter:
    ctx = request.auth_context
    return RetrievalAuthFilter(
        organization_id=request.organization_id,
        case_id=request.case_id,
        authorized_version_ids=ctx.authorized_version_ids(),
        authorized_document_ids=list(ctx.authorized_document_ids)
        + [v.document_id for v in ctx.authorized_document_versions],
        current_versions_only=request.current_versions_only,
        policy=RetrievalPolicy.AUTHORIZED_ONLY,
    )


MIXED_LEGAL_CONTEXT = 5  # the rule may sit a few ranks lower than for a pure legal question


def _run_legal(svc: Services, request, decision) -> AnswerPart:
    mixed = decision.metadata.outcome == RouterOutcome.MIXED
    question = legalize_query(request.question) if mixed else request.question
    try:
        return answer_legal(
            svc.conn, svc.embedder, svc.chat, svc.infos, question,
            source_ids=decision.source_ids,
            config=LegalConfig(
                approved_only=svc.legal_approved_only,
                context_articles=MIXED_LEGAL_CONTEXT if mixed else LegalConfig.context_articles,
                commit_to_stance=not mixed,
            ),
        )
    except Exception:  # noqa: BLE001 - a failing track must not take the other down
        return _simple_part(RagType.LEGAL, AnswerPartStatus.FAILED,
                            AbstentionCode.PROCESSING_FAILED, PROCESSING_FAILED_TEXT)


def _run_case(svc: Services, request) -> AnswerPart:
    auth = _auth_filter(request)
    if auth.is_empty():
        # Say nothing about whether the case exists (no metadata leak).
        return _simple_part(RagType.CASE, AnswerPartStatus.ABSTAINED,
                            AbstentionCode.CROSS_CASE_REQUEST, CROSS_CASE_TEXT)
    try:
        return answer_case(svc.conn, svc.embedder, svc.chat, auth, request.question,
                           svc.document_names, config=CaseConfig())
    except Exception:  # noqa: BLE001
        return _simple_part(RagType.CASE, AnswerPartStatus.FAILED,
                            AbstentionCode.PROCESSING_FAILED, PROCESSING_FAILED_TEXT)


def _overall_status(parts: List[AnswerPart]) -> AnswerStatus:
    answered = [p for p in parts if p.status == AnswerPartStatus.ANSWERED]
    if answered and len(answered) == len(parts):
        return AnswerStatus.ANSWERED
    if answered:
        return AnswerStatus.PARTIAL
    statuses = {p.status for p in parts}
    if statuses == {AnswerPartStatus.FAILED}:
        return AnswerStatus.FAILED
    if AnswerPartStatus.INSUFFICIENT_EVIDENCE in statuses:
        return AnswerStatus.INSUFFICIENT_EVIDENCE
    return AnswerStatus.ABSTAINED


def _mark_track_failures(parts: List[AnswerPart]) -> List[AnswerPart]:
    """In a PARTIAL response a crashed track reports PARTIAL_TRACK_FAILURE."""
    fixed = []
    for p in parts:
        if p.status == AnswerPartStatus.FAILED:
            p = p.model_copy(update={"abstention_code": AbstentionCode.PARTIAL_TRACK_FAILURE})
        fixed.append(p)
    return fixed


def _compose(request, decision: RouteDecision, parts: List[AnswerPart], svc: Services) -> AssistantResponse:
    status = _overall_status(parts)
    if status == AnswerStatus.PARTIAL:
        parts = _mark_track_failures(parts)

    legal_c, case_c, metas = [], [], []
    for p in parts:
        legal_c += p.citations.legal_citations
        case_c += p.citations.case_citations
        if p.retrieval_metadata:
            metas.append(p.retrieval_metadata)

    first_unanswered = next((p for p in parts if p.status != AnswerPartStatus.ANSWERED), None)
    code = reason = None
    if status != AnswerStatus.ANSWERED and first_unanswered:
        code, reason = first_unanswered.abstention_code, first_unanswered.abstention_reason

    if len(parts) == 1:
        answer = parts[0].answer
    else:
        answer = "\n\n".join(f"【{LABELS[p.source_scope]}】\n{p.answer}" for p in parts)

    return AssistantResponse(
        conversation_id=request.conversation_id or uuid4(),
        message_id=uuid4(),
        answer=answer,
        status=status,
        answer_parts=parts,
        rag_used=[p.source_scope for p in parts if p.status == AnswerPartStatus.ANSWERED],
        citations=CitationResolution(legal_citations=legal_c, case_citations=case_c),
        retrieval_metadata=metas,
        routing_metadata=decision.metadata,
        abstention_code=code,
        abstention_reason=reason,
        model_info={"model": getattr(svc.chat, "model", "unknown")},
    )


def answer_request(request: AssistantRequest, svc: Services) -> AssistantResponse:
    decision = route(request.question, request.mode, has_case=request.case_id is not None)
    outcome = decision.metadata.outcome

    if outcome == RouterOutcome.CLARIFICATION_REQUIRED:
        text = decision.clarification or "من فضلك وضّح سؤالك."
        part = _simple_part(RagType.LEGAL, AnswerPartStatus.ABSTAINED,
                            AbstentionCode.LOW_CONFIDENCE, text)
        return _compose(request, decision, [part], svc)

    if outcome == RouterOutcome.UNSUPPORTED:
        code = decision.abstention_code or AbstentionCode.OUT_OF_SCOPE
        text = {
            AbstentionCode.NO_LEGAL_SOURCE: "لا يوجد مصدر قانوني معتمد يغطي هذا السؤال.",
            AbstentionCode.PROMPT_INJECTION_BLOCKED: "تعذرت معالجة الطلب بشكل آمن.",
        }.get(code, "هذا السؤال خارج النطاق القانوني المدعوم.")
        part = _simple_part(RagType.LEGAL, AnswerPartStatus.ABSTAINED, code, text)
        return _compose(request, decision, [part], svc)

    parts: List[AnswerPart] = []
    if outcome in (RouterOutcome.LEGAL, RouterOutcome.MIXED):
        parts.append(_run_legal(svc, request, decision))
    if outcome in (RouterOutcome.CASE, RouterOutcome.MIXED):
        parts.append(_run_case(svc, request))
    return _compose(request, decision, parts, svc)
