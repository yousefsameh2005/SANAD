"""Case answer: retrieve from the authorized case documents only.

Isolation is enforced twice: ``CaseRetriever`` filters by organization, case and
authorized versions in SQL, and an empty authorization filter is refused before
any query runs. Quoted segments are the retrieved text verbatim.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import List, Mapping
from uuid import UUID

from app.answer.citations import case_citation_from_hit
from app.answer.legal import _clean_references
from app.answer.prompts import CASE_SYSTEM, INSUFFICIENT_MARKER, case_user_prompt
from app.answer.verify import verify_polarity
from app.llm.chat import ChatClient, LLMError
from app.retrieval.search import CaseRetriever, dense_case
from app.shared.enums.statuses import (
    AbstentionCode,
    AnswerPartStatus,
    AnswerSegmentKind,
    RagType,
)
from app.shared.schemas.assistant import AnswerPart, AnswerSegment
from app.shared.schemas.auth import RetrievalAuthFilter
from app.shared.schemas.citations import CitationResolution
from app.shared.schemas.member4 import RetrievalMetadata

# Calibrated on the fixtures: in-scope top-1 cosine >= 0.546, questions about
# facts absent from the selected case <= 0.464. Re-check with more cases.
DEFAULT_MIN_DENSE_SCORE = 0.50
CONTEXT_CHUNKS = 3
MAX_PASSAGE_CHARS = 1200

MESSAGES = {
    AbstentionCode.NOT_IN_CASE_DOCUMENTS: "المعلومة غير مذكورة في مستندات القضية المرفوعة.",
    AbstentionCode.LOW_CONFIDENCE: "المقتطفات المتاحة لا تكفي للإجابة بدرجة موثوقة.",
    AbstentionCode.PROCESSING_FAILED: "تعذر توليد الإجابة. حاول مرة أخرى.",
}


@dataclass(frozen=True)
class CaseConfig:
    min_dense_score: float = DEFAULT_MIN_DENSE_SCORE
    context_chunks: int = CONTEXT_CHUNKS
    verify: bool = True


DERIVED_CHUNK_TYPES = ("ENTITY", "FINDING")


def _hit_title(name: str, hit) -> str:
    if hit.chunk_type == "ENTITY":
        return f"حقيقة معتمدة مستخرجة من {name}"
    if hit.chunk_type == "FINDING":
        return "ملاحظة من تحليل القضية (ليست نصاً من المستند)"
    return _title(name, hit.clause_label)


def _part(status, code, meta, citations=None, quoted=()) -> AnswerPart:
    text = MESSAGES[code]
    return AnswerPart(
        source_scope=RagType.CASE,
        answer=text,
        status=status,
        segments=[AnswerSegment(kind=AnswerSegmentKind.GENERATED, text=text), *quoted],
        citations=CitationResolution(case_citations=list(citations or [])),
        retrieval_metadata=meta,
        abstention_code=code,
        abstention_reason=text,
    )


def _title(name: str, clause: str | None) -> str:
    return f"{name} - {clause}" if clause else name


def answer_case(
    conn,
    embedder,
    chat: ChatClient,
    auth: RetrievalAuthFilter,
    question: str,
    document_names: Mapping[UUID, str],
    *,
    config: CaseConfig = CaseConfig(),
) -> AnswerPart:
    auth.validate_not_empty()  # case_id alone is never authorization
    started = time.perf_counter()
    top = dense_case(conn, embedder.embed_query(question), auth, k=1)

    def meta(retrieved: int) -> RetrievalMetadata:
        return RetrievalMetadata(
            rag_type=RagType.CASE,
            query=question,
            filters_applied={
                "case_scoped": True,
                "authorized_versions": len(auth.authorized_version_ids),
                "authorized_documents": len(auth.authorized_document_ids),
            },
            total_candidates=len(top),
            retrieved_count=retrieved,
            retrieval_time_ms=int((time.perf_counter() - started) * 1000),
            min_relevance_score=config.min_dense_score,
        )

    if not top or top[0].score < config.min_dense_score:
        return _part(AnswerPartStatus.ABSTAINED, AbstentionCode.NOT_IN_CASE_DOCUMENTS, meta(0))

    hits = CaseRetriever(conn, embedder).search(question, auth, k=config.context_chunks)
    names = [document_names.get(h.document_id) or h.document_name or h.document_type for h in hits]
    citations = [
        case_citation_from_hit(h, n, relevance_score=top[0].score) for h, n in zip(hits, names)
    ]
    passages = [
        (_hit_title(n, h), h.content[:MAX_PASSAGE_CHARS]) for n, h in zip(names, hits)
    ]
    user_prompt = case_user_prompt(question, passages)
    try:
        reply = chat.complete(CASE_SYSTEM, user_prompt)
    except LLMError:
        return _part(AnswerPartStatus.FAILED, AbstentionCode.PROCESSING_FAILED, meta(len(hits)))

    # Only verbatim document text is a quote. ENTITY / FINDING chunks are
    # structured restatements: they are cited (and the model sees them labelled)
    # but never shown as an excerpt of the document.
    quoted: List[AnswerSegment] = [
        AnswerSegment(kind=AnswerSegmentKind.QUOTED, text=h.content, citation_index=i)
        for i, h in enumerate(hits)
        if h.chunk_type not in DERIVED_CHUNK_TYPES
    ]
    if reply.strip().upper().startswith(INSUFFICIENT_MARKER):
        return _part(
            AnswerPartStatus.INSUFFICIENT_EVIDENCE, AbstentionCode.NOT_IN_CASE_DOCUMENTS,
            meta(len(hits)), citations, quoted,
        )

    explanation = _clean_references(reply.strip(), len(hits))
    if config.verify and verify_polarity(chat, question, user_prompt, explanation) is False:
        return _part(
            AnswerPartStatus.INSUFFICIENT_EVIDENCE, AbstentionCode.LOW_CONFIDENCE,
            meta(len(hits)), citations, quoted,
        )
    return AnswerPart(
        source_scope=RagType.CASE,
        answer=explanation,
        status=AnswerPartStatus.ANSWERED,
        segments=[AnswerSegment(kind=AnswerSegmentKind.GENERATED, text=explanation), *quoted],
        citations=CitationResolution(case_citations=citations),
        confidence=min(1.0, max(0.0, top[0].score)),
        retrieval_metadata=meta(len(hits)),
    )
