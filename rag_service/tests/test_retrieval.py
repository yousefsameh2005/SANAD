"""Tests for hybrid retrieval.

Pure tests (tokenizer, BM25, RRF) always run. Database tests skip unless the
indexed corpus is present; they use fake embeddings so Ollama is not needed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List
from uuid import UUID

import pytest
from psycopg import Connection

from app.eval.recall import load_case_scope
from app.retrieval.search import (
    CaseRetriever,
    LegalRetriever,
    LexicalIndex,
    dense_case,
    dense_legal,
    reciprocal_rank_fusion,
    tokenize,
)
from app.shared.schemas.auth import RetrievalAuthFilter
from app.store.db import connect

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
SOURCE_ID = "civil_code_131_1948"
DIM = 1024


@dataclass(frozen=True)
class Doc:
    chunk_id: str
    content: str
    score: float = 0.0
    dense_rank: int | None = None
    lexical_rank: int | None = None


class FakeEmbedder:
    """Deterministic vectors; enough to exercise SQL and fusion."""

    model = "fake-bge"

    def embed_query(self, text: str) -> List[float]:
        seed = sum(ord(char) for char in text)
        return [float((seed + index) % 997) / 997.0 for index in range(DIM)]


@pytest.fixture(scope="module")
def conn() -> Connection:
    try:
        connection = connect(timeout=3)
        legal = connection.execute("SELECT count(*) FROM legal_chunks").fetchone()[0]
        case = connection.execute("SELECT count(*) FROM case_chunks").fetchone()[0]
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"indexed PostgreSQL corpus is not available: {exc}")
    if legal == 0 or case == 0:
        pytest.skip("corpus is empty; run scripts/index_corpora.py first")
    yield connection
    connection.close()


# ---------------------------------------------------------------------------
# Tokenizer / BM25 / RRF
# ---------------------------------------------------------------------------
def test_tokenizer_strips_diacritics_and_normalizes_digits():
    tokens = tokenize("المُنبِّه والموكِّل ١٢٣")

    assert "المنبه" in tokens
    assert "والموكل" in tokens
    assert "123" in tokens


def test_lexical_index_ranks_the_exact_term_first():
    index = LexicalIndex(
        [
            Doc("a", "عقد بيع"),
            Doc("b", "عقد إيجار"),
            Doc("c", "تقادم الالتزام بانقضاء خمس عشرة سنة"),
        ]
    )

    hits = index.search("تقادم", k=3)

    assert hits
    assert hits[0].chunk_id == "c"
    assert hits[0].score > 0


def test_lexical_index_returns_nothing_for_an_unknown_term():
    index = LexicalIndex([Doc("a", "عقد بيع"), Doc("b", "عقد إيجار")])

    assert index.search("بلوتونيوم", k=3) == []


def test_rrf_prefers_an_item_ranked_by_both_sources():
    a = Doc("a", "first dense")
    b = Doc("b", "shared")
    c = Doc("c", "first lexical")

    fused = reciprocal_rank_fusion([[a, b], [b, c]])

    assert [item.chunk_id for item in fused][0] == "b"
    shared = next(item for item in fused if item.chunk_id == "b")
    assert shared.dense_rank == 2
    assert shared.lexical_rank == 1
    assert shared.score == pytest.approx(1 / 62 + 1 / 61)


def test_rrf_keeps_items_that_only_one_source_found():
    fused = reciprocal_rank_fusion([[Doc("a", "dense only")], [Doc("b", "lexical only")]])

    assert {item.chunk_id for item in fused} == {"a", "b"}
    assert [item.chunk_id for item in fused] == ["a", "b"]  # both rank 1, tie by id


# ---------------------------------------------------------------------------
# Database retrieval
# ---------------------------------------------------------------------------
def test_dense_legal_respects_source_and_returns_k(conn: Connection):
    hits = dense_legal(
        conn,
        FakeEmbedder().embed_query("ما مدة التقادم؟"),
        k=5,
        approved_only=False,
        source_ids=[SOURCE_ID],
    )

    assert len(hits) == 5
    assert {hit.legal_source_id for hit in hits} == {SOURCE_ID}
    assert all(hit.article_number > 0 for hit in hits)


def test_dense_legal_without_pending_permission_is_empty(conn: Connection):
    hits = dense_legal(
        conn,
        FakeEmbedder().embed_query("ما مدة التقادم؟"),
        k=5,
        approved_only=True,
        source_ids=[SOURCE_ID],
    )

    assert hits == []


def test_case_scope_contains_all_fixture_documents():
    scope = load_case_scope(FIXTURES, "case_001")

    assert len(scope.auth.authorized_version_ids) == 4
    assert len(scope.documents) == 4
    assert set(scope.documents.values()) == {
        "sale_contract.pdf",
        "official_notice.pdf",
        "power_of_attorney.pdf",
        "national_id.pdf",
    }


def test_dense_case_only_returns_the_authorized_case(conn: Connection):
    scope_one = load_case_scope(FIXTURES, "case_001")
    scope_two = load_case_scope(FIXTURES, "case_002")
    vector = FakeEmbedder().embed_query("تاريخ استحقاق الثمن")

    hits_one = dense_case(conn, vector, scope_one.auth, k=10)
    hits_two = dense_case(conn, vector, scope_two.auth, k=10)

    assert hits_one and hits_two
    assert {hit.case_id for hit in hits_one} == {scope_one.auth.case_id}
    assert {hit.case_id for hit in hits_two} == {scope_two.auth.case_id}
    assert {hit.organization_id for hit in hits_one} == {scope_one.auth.organization_id}


def test_case_search_rejects_case_id_without_authorization(conn: Connection):
    with pytest.raises(ValueError, match="case_id alone is not authorization"):
        dense_case(
            conn,
            FakeEmbedder().embed_query("سؤال"),
            RetrievalAuthFilter(
                organization_id=UUID(
                    json.loads((FIXTURES / "case_001" / "case.json").read_text("utf-8"))[
                        "organization_id"
                    ]
                ),
                case_id=UUID(
                    json.loads((FIXTURES / "case_001" / "case.json").read_text("utf-8"))[
                        "case_id"
                    ]
                ),
            ),
        )


def test_other_organization_gets_no_case_hits(conn: Connection):
    scope = load_case_scope(FIXTURES, "case_001")
    foreign = RetrievalAuthFilter(
        organization_id=UUID(int=1),
        case_id=scope.auth.case_id,
        authorized_version_ids=list(scope.auth.authorized_version_ids),
    )

    assert dense_case(conn, FakeEmbedder().embed_query("سؤال"), foreign, k=10) == []


def test_hybrid_legal_ranks_the_expected_article(conn: Connection):
    retriever = LegalRetriever(
        conn, FakeEmbedder(), approved_only=False, source_ids=[SOURCE_ID]
    )

    lexical = retriever.search("ما المدة التي يتقادم بها الالتزام؟", k=5, mode="lexical")
    hybrid = retriever.search("ما المدة التي يتقادم بها الالتزام؟", k=5, mode="hybrid")

    assert lexical[0].article_number == 374
    assert hybrid
    assert all(hit.chunk_id for hit in hybrid)
    assert any(hit.article_number == 374 for hit in hybrid)


def test_hybrid_case_stays_inside_the_authorized_case(conn: Connection):
    scope = load_case_scope(FIXTURES, "case_001")
    retriever = CaseRetriever(conn, FakeEmbedder())

    hits = retriever.search("المهلة خمسة عشر يوماً", scope.auth, k=5, mode="hybrid")

    assert hits
    assert {hit.case_id for hit in hits} == {scope.auth.case_id}
    assert all(hit.version_id in scope.auth.authorized_version_ids for hit in hits)


def test_dense_legal_with_a_tiny_source_still_returns_k(conn: Connection):
    """Regression: HNSW post-filtering returned 0 rows for a small statute
    (default ef_search=40) when the query was nearer to another statute."""
    hits = dense_legal(
        conn,
        FakeEmbedder().embed_query("ما مدة التقادم؟"),
        k=5,
        approved_only=False,
        source_ids=["arbitration_law_27_1994"],
    )
    assert len(hits) == 5
    assert {hit.legal_source_id for hit in hits} == {"arbitration_law_27_1994"}
