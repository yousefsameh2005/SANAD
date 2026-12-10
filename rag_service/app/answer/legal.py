"""Legal answer: retrieve statute articles, let the LLM explain them, quote them.

Safety layers, in order: (1) dense-score gate so unrelated questions abstain
before any LLM call; (2) the prompt contains only retrieved articles;
(3) quoted segments are the retrieved text verbatim, never LLM output;
(4) a part is ANSWERED only if it carries citations.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from app.answer.citations import LegalSourceInfo, legal_citation_from_hit
from app.answer.prompts import (
    INSUFFICIENT_MARKER,
    LEGAL_SYSTEM,
    legal_user_prompt,
)
from app.answer.verify import is_yes_no_question, verify_polarity
from app.llm.chat import ChatClient, LLMError
from app.retrieval.search import LegalRetriever, dense_legal
from app.shared.enums.statuses import (
    AbstentionCode,
    AnswerPartStatus,
    AnswerSegmentKind,
    RagType,
)
from app.shared.schemas.assistant import AnswerPart, AnswerSegment
from app.shared.schemas.citations import CitationResolution
from app.shared.schemas.member4 import RetrievalMetadata

# bge-m3 cosine cannot separate in-scope from out-of-scope cleanly: on golden
# v0.2 the lowest in-scope question scores 0.553 while an out-of-scope one
# scores 0.558. So this is only a loose last-resort gate; the router is the
# primary guard against unsupported laws. Re-calibrate when the set grows.
DEFAULT_MIN_DENSE_SCORE = 0.50
CONTEXT_ARTICLES = 3
MAX_PASSAGE_CHARS = 1200

MESSAGES = {
    AbstentionCode.NO_LEGAL_SOURCE: "لا يوجد مصدر قانوني معتمد يغطي هذا السؤال.",
    AbstentionCode.LOW_CONFIDENCE: "المصادر المتاحة لا تكفي للإجابة بدرجة موثوقة.",
    AbstentionCode.PROCESSING_FAILED: "تعذر توليد الإجابة. حاول مرة أخرى.",
}


@dataclass(frozen=True)
class LegalConfig:
    min_dense_score: float = DEFAULT_MIN_DENSE_SCORE
    context_articles: int = CONTEXT_ARTICLES
    approved_only: bool = True
    verify: bool = True
    # False for the legal half of a mixed question: whether the case facts
    # satisfy a rule is not decidable from the statute alone.
    commit_to_stance: bool = True


def _abstain(status, code, question, meta) -> AnswerPart:
    text = MESSAGES[code]
    return AnswerPart(
        source_scope=RagType.LEGAL,
        answer=text,
        status=status,
        segments=[AnswerSegment(kind=AnswerSegmentKind.GENERATED, text=text)],
        retrieval_metadata=meta,
        abstention_code=code,
        abstention_reason=text,
    )


def _clean_references(text: str, max_index: int) -> str:
    """Drop [n] markers that point at nothing; the model must not invent sources."""
    return re.sub(r"\[(\d+)\]", lambda m: m.group(0) if 1 <= int(m.group(1)) <= max_index else "", text)


def answer_legal(
    conn,
    embedder,
    chat: ChatClient,
    infos: Dict[str, LegalSourceInfo],
    question: str,
    *,
    source_ids: Optional[Sequence[str]] = None,
    config: LegalConfig = LegalConfig(),
) -> AnswerPart:
    started = time.perf_counter()
    vector = embedder.embed_query(question)
    top = dense_legal(
        conn, vector, k=1, approved_only=config.approved_only, source_ids=source_ids
    )

    def meta(retrieved: int) -> RetrievalMetadata:
        return RetrievalMetadata(
            rag_type=RagType.LEGAL,
            query=question,
            filters_applied={
                "source_ids": list(source_ids) if source_ids else "ALL_APPROVED",
                "approved_only": config.approved_only,
            },
            total_candidates=len(top),
            retrieved_count=retrieved,
            retrieval_time_ms=int((time.perf_counter() - started) * 1000),
            min_relevance_score=config.min_dense_score,
        )

    if not top or top[0].score < config.min_dense_score:
        return _abstain(AnswerPartStatus.ABSTAINED, AbstentionCode.NO_LEGAL_SOURCE, question, meta(0))

    retriever = LegalRetriever(
        conn, embedder, approved_only=config.approved_only, source_ids=source_ids
    )
    hits = retriever.search(question, k=config.context_articles)
    citations = [legal_citation_from_hit(h, infos, relevance_score=top[0].score) for h in hits]

    yes_no = is_yes_no_question(question)
    quoted = [
        AnswerSegment(kind=AnswerSegmentKind.QUOTED, text=hit.content, citation_index=i)
        for i, hit in enumerate(hits)
    ]
    if yes_no and not config.commit_to_stance:
        text = ("الحكم على هذه الواقعة يتوقف على وقائع القضية؛ "
                "المواد المرفقة هي النصوص القانونية ذات الصلة.")
        return AnswerPart(
            source_scope=RagType.LEGAL, answer=text,
            status=AnswerPartStatus.INSUFFICIENT_EVIDENCE,
            segments=[AnswerSegment(kind=AnswerSegmentKind.GENERATED, text=text), *quoted],
            citations=CitationResolution(legal_citations=citations),
            retrieval_metadata=meta(len(hits)),
            abstention_code=AbstentionCode.LOW_CONFIDENCE,
            abstention_reason="yes/no stance withheld: depends on case facts",
        )
    # A yes/no stance is read from the single best article. With three or five
    # articles in context the 3b model flipped correct answers (golden L23,
    # L30); with one it was right on all ten stance questions.
    llm_hits = hits[:1] if yes_no else hits
    passages = [
        (c.law_name, c.article_number, h.content[:MAX_PASSAGE_CHARS])
        for c, h in zip(citations[: len(llm_hits)], llm_hits)
    ]
    user_prompt = legal_user_prompt(question, passages)
    try:
        reply = chat.complete(LEGAL_SYSTEM, user_prompt)
    except LLMError:
        part = _abstain(AnswerPartStatus.FAILED, AbstentionCode.PROCESSING_FAILED, question, meta(len(hits)))
        return part

    if reply.strip().upper().startswith(INSUFFICIENT_MARKER):
        return _abstain(
            AnswerPartStatus.INSUFFICIENT_EVIDENCE, AbstentionCode.LOW_CONFIDENCE, question, meta(len(hits))
        )

    explanation = _clean_references(reply.strip(), len(passages))
    if config.verify and verify_polarity(chat, question, user_prompt, explanation) is False:
        # The model contradicted itself: show the articles, assert no stance.
        text = MESSAGES[AbstentionCode.LOW_CONFIDENCE]
        return AnswerPart(
            source_scope=RagType.LEGAL,
            answer=text,
            status=AnswerPartStatus.INSUFFICIENT_EVIDENCE,
            segments=[AnswerSegment(kind=AnswerSegmentKind.GENERATED, text=text), *quoted],
            citations=CitationResolution(legal_citations=citations),
            retrieval_metadata=meta(len(hits)),
            abstention_code=AbstentionCode.LOW_CONFIDENCE,
            abstention_reason="verification: second reading of the sources disagreed with the answer",
        )
    segments: List[AnswerSegment] = [
        AnswerSegment(kind=AnswerSegmentKind.GENERATED, text=explanation), *quoted
    ]
    return AnswerPart(
        source_scope=RagType.LEGAL,
        answer=explanation,
        status=AnswerPartStatus.ANSWERED,
        segments=segments,
        citations=CitationResolution(legal_citations=citations),
        confidence=min(1.0, max(0.0, top[0].score)),
        retrieval_metadata=meta(len(hits)),
    )
