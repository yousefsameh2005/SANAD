"""Retrieval evaluation on the golden set.

This measures retrieval **before any LLM**:

- `Recall@K`: was the expected article/document inside the first K results?
- `MRR`: how high did the first correct result appear?

Hybrid questions are graded on both tracks; a legal hit alone does not count.
Abstention questions are excluded here -- they measure refusal behaviour, which
belongs to the answering layer (Phase 7), not to retrieval.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence
from uuid import UUID

from psycopg import Connection

from app.eval.golden_set import GoldenQuestion, GoldenSet
from app.retrieval.search import (
    MODES,
    CaseHit,
    CaseRetriever,
    LegalHit,
    LegalRetriever,
    Mode,
)
from app.shared.schemas.auth import RetrievalAuthFilter
from app.shared.schemas.member1 import Member1Output

DEFAULT_K_VALUES = (1, 3, 5, 10)


@dataclass(frozen=True)
class CaseScope:
    auth: RetrievalAuthFilter
    documents: Dict[str, str]  # document_id -> source filename


@dataclass(frozen=True)
class QuestionOutcome:
    question_id: str
    track: str
    mode: str
    legal_rank: Optional[int]
    case_rank: Optional[int]
    clause_rank: Optional[int]

    def legal_hit(self, k: int) -> bool:
        return self.legal_rank is not None and self.legal_rank <= k

    def case_hit(self, k: int) -> bool:
        return self.case_rank is not None and self.case_rank <= k

    def hit(self, k: int) -> bool:
        if self.track == "LEGAL":
            return self.legal_hit(k)
        if self.track == "CASE":
            return self.case_hit(k)
        return self.legal_hit(k) and self.case_hit(k)

    def rank(self) -> Optional[int]:
        """Rank of the first fully correct hit (both tracks for HYBRID)."""
        if self.track == "LEGAL":
            return self.legal_rank
        if self.track == "CASE":
            return self.case_rank
        if self.legal_rank is None or self.case_rank is None:
            return None
        return max(self.legal_rank, self.case_rank)


@dataclass(frozen=True)
class EvaluationReport:
    modes: Sequence[Mode]
    k_values: Sequence[int]
    outcomes: Sequence[QuestionOutcome]
    abstentions_excluded: int

    def summary(self) -> List[Dict[str, object]]:
        rows: List[Dict[str, object]] = []
        for mode in self.modes:
            for track in ("LEGAL", "CASE", "HYBRID"):
                items = [
                    outcome
                    for outcome in self.outcomes
                    if outcome.mode == mode and outcome.track == track
                ]
                if not items:
                    continue
                recall = {
                    k: sum(1 for item in items if item.hit(k)) / len(items)
                    for k in self.k_values
                }
                reciprocal = [
                    1.0 / item.rank()
                    for item in items
                    if item.rank() is not None
                ]
                rows.append(
                    {
                        "mode": mode,
                        "track": track,
                        "count": len(items),
                        "recall": recall,
                        "mrr": sum(reciprocal) / len(items),
                    }
                )
        return rows


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def load_case_scope(fixtures_dir: str | Path, case_key: str) -> CaseScope:
    case_dir = Path(fixtures_dir) / case_key
    manifest = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    documents = [
        Member1Output.model_validate(
            json.loads((case_dir / item["path"]).read_text(encoding="utf-8"))
        )
        for item in manifest["documents"]
    ]
    auth = RetrievalAuthFilter(
        organization_id=UUID(manifest["organization_id"]),
        case_id=UUID(manifest["case_id"]),
        authorized_version_ids=[document.version_id for document in documents],
    )
    mapping = {
        str(document.document_id): document.metadata.get("source_pdf", "")
        for document in documents
    }
    return CaseScope(auth=auth, documents=mapping)


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------
def _first_rank(predicate, hits: Sequence[object]) -> Optional[int]:
    for rank, hit in enumerate(hits, start=1):
        if predicate(hit):
            return rank
    return None


def _legal_rank(hits: Sequence[LegalHit], expected: Sequence[int]) -> Optional[int]:
    return _first_rank(lambda hit: hit.article_number in expected, hits)


def _case_rank(
    hits: Sequence[CaseHit], scope: CaseScope, expected: Sequence[str]
) -> Optional[int]:
    return _first_rank(
        lambda hit: scope.documents.get(str(hit.document_id)) in expected, hits
    )


def _clause_rank(hits: Sequence[CaseHit], expected: Sequence[str]) -> Optional[int]:
    if not expected:
        return None
    return _first_rank(lambda hit: hit.clause_label in expected, hits)


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------
def evaluate_retrieval(
    conn: Connection,
    embedder,
    golden: GoldenSet,
    fixtures_dir: str | Path,
    *,
    modes: Sequence[Mode] = MODES,
    k_values: Sequence[int] = DEFAULT_K_VALUES,
    approved_only: bool = True,
    source_ids: Optional[Sequence[str]] = None,
) -> EvaluationReport:
    if not k_values:
        raise ValueError("k_values must not be empty")
    max_k = max(k_values)

    # One retriever per statute. The lexical index is based on the rows of a
    # single source, so mixing sources would let a Constitution question be
    # answered from the Civil Code.
    if source_ids is not None:
        legal_retrievers = {
            "__explicit__": LegalRetriever(
                conn,
                embedder,
                approved_only=approved_only,
                source_ids=list(source_ids),
            )
        }
        explicit_sources = True
    else:
        legal_retrievers = {
            source_id: LegalRetriever(
                conn,
                embedder,
                approved_only=approved_only,
                source_ids=[source_id],
            )
            for source_id in golden.legal_source_ids
        }
        explicit_sources = False

    case_scopes = {
        case_key: load_case_scope(fixtures_dir, case_key)
        for case_key in golden.fixtures
    }
    case_retriever = CaseRetriever(conn, embedder)

    outcomes: List[QuestionOutcome] = []
    abstentions = 0

    for question in golden.questions:
        if question.abstention is not None:
            abstentions += 1
            continue
        legal_retriever = (
            legal_retrievers["__explicit__"]
            if explicit_sources
            else legal_retrievers[golden.source_for(question)]
        )
        for mode in modes:
            outcomes.append(
                _evaluate_question(
                    question,
                    mode,
                    max_k=max_k,
                    legal_retriever=legal_retriever,
                    case_retriever=case_retriever,
                    case_scopes=case_scopes,
                )
            )

    return EvaluationReport(
        modes=tuple(modes),
        k_values=tuple(k_values),
        outcomes=outcomes,
        abstentions_excluded=abstentions,
    )


def _evaluate_question(
    question: GoldenQuestion,
    mode: Mode,
    *,
    max_k: int,
    legal_retriever: LegalRetriever,
    case_retriever: CaseRetriever,
    case_scopes: Dict[str, CaseScope],
) -> QuestionOutcome:
    legal_rank: Optional[int] = None
    case_rank: Optional[int] = None
    clause_rank: Optional[int] = None

    if question.track in ("LEGAL", "HYBRID"):
        legal_hits = legal_retriever.search(question.question, k=max_k, mode=mode)
        legal_rank = _legal_rank(legal_hits, question.expected.articles)

    if question.track in ("CASE", "HYBRID"):
        if question.case_key is None:
            raise ValueError(f"{question.id}: CASE/HYBRID needs a case_key")
        scope = case_scopes[question.case_key]
        case_hits = case_retriever.search(
            question.question, scope.auth, k=max_k, mode=mode
        )
        case_rank = _case_rank(case_hits, scope, question.expected.documents)
        clause_rank = _clause_rank(case_hits, question.expected.clauses)

    return QuestionOutcome(
        question_id=question.id,
        track=question.track,
        mode=mode,
        legal_rank=legal_rank,
        case_rank=case_rank,
        clause_rank=clause_rank,
    )
