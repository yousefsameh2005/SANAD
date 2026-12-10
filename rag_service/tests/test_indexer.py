"""Tests for corpus indexing.

The database is required; tests skip when it is not reachable. Every test runs
inside a transaction that is rolled back, so the real index is never touched.

Embeddings are faked: this module tests loading/idempotency/scope rules, not
Ollama (that has its own tests).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, List

import pytest
from psycopg import Connection

from app.ingest.case_chunks import CaseChunk
from app.shared.schemas.member1 import Member1Output
from app.store.db import connect, ensure_schema
from app.store.indexer import (
    IndexStats,
    LegalArticleRecord,
    index_case_chunks,
    index_legal,
    load_case_fixtures,
    load_legal_jsonl,
    verify_index,
    vector_literal,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
DIM = 1024


class FakeEmbedder:
    model = "fake-bge"

    def __init__(self, dimension: int = DIM) -> None:
        self.dimension = dimension
        self.calls = 0
        self.batch_sizes: List[int] = []

    def _vector(self, text: str) -> List[float]:
        seed = sum(ord(char) for char in text)
        return [float((seed + index) % 997) / 997.0 for index in range(self.dimension)]

    def embed_texts(self, texts: Iterable[str], *, use_cache: bool = True):
        items = list(texts)
        self.calls += 1
        self.batch_sizes.append(len(items))
        return [self._vector(text) for text in items]


@pytest.fixture(scope="module")
def conn() -> Connection:
    try:
        connection = connect(timeout=3)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PostgreSQL is not available: {exc}")
    ensure_schema(connection)
    yield connection
    connection.close()


@pytest.fixture()
def tx(conn: Connection):
    conn.rollback()
    try:
        yield conn
    finally:
        conn.rollback()


def make_record(
    number: int,
    text: str | None = None,
    *,
    source_id: str = "test_source",
    version: str = "0.0.1",
) -> LegalArticleRecord:
    return LegalArticleRecord(
        corpus_type="LEGAL",
        legal_source_id=source_id,
        source_type="CIVIL_CODE",
        law_name="قانون تجريبي",
        law_number="1",
        law_year=2000,
        corpus_version=version,
        article_number=number,
        article_text=text or f"نص المادة {number}",
        page_number=1,
        page_end=2,
        chunk_id=f"{source_id}:v{version}:art-{number:04d}",
    )


def legal_count(conn: Connection, source_id: str = "test_source") -> int:
    return conn.execute(
        "SELECT count(*) FROM legal_chunks WHERE legal_source_id = %s", (source_id,)
    ).fetchone()[0]


def case_count(conn: Connection, case_id) -> int:
    return conn.execute(
        "SELECT count(*) FROM case_chunks WHERE case_id = %s", (case_id,)
    ).fetchone()[0]


# ---------------------------------------------------------------------------
# Legal
# ---------------------------------------------------------------------------
def test_legal_index_is_idempotent(tx: Connection):
    fake = FakeEmbedder()
    records = [make_record(number) for number in (1, 2, 3)]

    first = index_legal(tx, records, fake, embedding_model="fake-bge")
    assert first == IndexStats(inserted=3, updated=0, deleted=0, total=3)
    assert legal_count(tx) == 3

    second = index_legal(tx, records, fake, embedding_model="fake-bge")
    assert second == IndexStats(inserted=0, updated=3, deleted=0, total=3)
    assert legal_count(tx) == 3


def test_legal_index_deletes_rows_that_left_the_scope(tx: Connection):
    fake = FakeEmbedder()
    index_legal(
        tx,
        [make_record(number) for number in (1, 2, 3)],
        fake,
        embedding_model="fake-bge",
    )

    stats = index_legal(
        tx, [make_record(number) for number in (1, 2)], fake, embedding_model="fake-bge"
    )

    assert stats.deleted == 1
    assert legal_count(tx) == 2


def test_legal_index_updates_content_and_keeps_approval(tx: Connection):
    fake = FakeEmbedder()
    index_legal(
        tx,
        [make_record(1, "النص القديم")],
        fake,
        embedding_model="fake-bge",
        approval_status="APPROVED",
    )

    index_legal(
        tx,
        [make_record(1, "النص الجديد بعد التصحيح")],
        fake,
        embedding_model="fake-bge",
        approval_status="APPROVED",
    )

    row = tx.execute(
        """
        SELECT content, approval_status, embedding_model,
               vector_dims(embedding), page_number, page_end
        FROM legal_chunks WHERE chunk_id = %s
        """,
        ("test_source:v0.0.1:art-0001",),
    ).fetchone()
    assert row == ("النص الجديد بعد التصحيح", "APPROVED", "fake-bge", DIM, 1, 2)


def test_legal_indexes_multiple_sources_independently(tx: Connection):
    fake = FakeEmbedder()
    index_legal(
        tx,
        [make_record(1, source_id="source_a")],
        fake,
        embedding_model="fake-bge",
    )
    index_legal(
        tx,
        [make_record(1, source_id="source_b"), make_record(2, source_id="source_b")],
        fake,
        embedding_model="fake-bge",
    )

    # Re-indexing source B must not delete source A.
    index_legal(
        tx,
        [make_record(1, source_id="source_b")],
        fake,
        embedding_model="fake-bge",
    )

    assert legal_count(tx, "source_a") == 1
    assert legal_count(tx, "source_b") == 1


def test_legal_rejects_unknown_approval_status(tx: Connection):
    fake = FakeEmbedder()
    with pytest.raises(ValueError, match="approval_status"):
        index_legal(
            tx,
            [make_record(1)],
            fake,
            embedding_model="fake-bge",
            approval_status="MAYBE",
        )


# ---------------------------------------------------------------------------
# Case
# ---------------------------------------------------------------------------
def test_load_case_fixtures_builds_expected_chunks():
    chunks = load_case_fixtures(FIXTURES, ["case_001"])

    manifest = json.loads((FIXTURES / "case_001" / "case.json").read_text("utf-8"))
    assert len(chunks) == 15
    assert {str(chunk.organization_id) for chunk in chunks} == {
        manifest["organization_id"]
    }
    assert {str(chunk.case_id) for chunk in chunks} == {manifest["case_id"]}
    assert len({chunk.chunk_id for chunk in chunks}) == 15


def test_case_index_is_idempotent_and_scoped(tx: Connection):
    fake = FakeEmbedder()
    case_one = load_case_fixtures(FIXTURES, ["case_001"])
    case_two = load_case_fixtures(FIXTURES, ["case_002"])
    case_one_id = case_one[0].case_id
    case_two_id = case_two[0].case_id

    # The real index may already contain these fixture cases. Clear the scope
    # inside the test transaction so insert/update numbers are deterministic;
    # the rollback restores the real index afterwards.
    tx.execute(
        "DELETE FROM case_chunks WHERE case_id = ANY(%s)",
        ([case_one_id, case_two_id],),
    )

    first = index_case_chunks(tx, case_one, fake, embedding_model="fake-bge")
    assert first.inserted == len(case_one)
    index_case_chunks(tx, case_two, fake, embedding_model="fake-bge")

    # Re-index case_001 and subset it: case_002 must be untouched.
    second = index_case_chunks(tx, case_one, fake, embedding_model="fake-bge")
    assert second == IndexStats(
        inserted=0, updated=len(case_one), deleted=0, total=len(case_one)
    )
    subset = case_one[:5]
    third = index_case_chunks(tx, subset, fake, embedding_model="fake-bge")
    assert third.deleted == len(case_one) - len(subset)

    assert case_count(tx, case_one_id) == len(subset)
    assert case_count(tx, case_two_id) == len(case_two)


def test_case_rows_keep_citation_metadata(tx: Connection):
    fake = FakeEmbedder()
    chunks = load_case_fixtures(FIXTURES, ["case_001"])
    index_case_chunks(tx, chunks, fake, embedding_model="fake-bge")

    chunk: CaseChunk = next(c for c in chunks if c.clause_label == "البند الخامس")
    row = tx.execute(
        """
        SELECT chunk_type, page_number, start_char, end_char,
               bbox->>'x', bbox->>'y', bbox->>'width', bbox->>'height',
               section_title, clause_label, vector_dims(embedding)
        FROM case_chunks WHERE chunk_id = %s
        """,
        (chunk.chunk_id,),
    ).fetchone()

    assert row[0] == "CLAUSE"
    assert row[1] == chunk.page_number
    assert row[2] == chunk.start_char
    assert row[3] == chunk.end_char
    assert tuple(float(value) for value in row[4:8]) == pytest.approx(
        (
            chunk.bbox.x,
            chunk.bbox.y,
            chunk.bbox.width,
            chunk.bbox.height,
        )
    )
    assert row[8] == chunk.section_title
    assert row[9] == "البند الخامس"
    assert row[10] == DIM


# ---------------------------------------------------------------------------
# Records / verification
# ---------------------------------------------------------------------------
def test_load_legal_jsonl_rejects_unknown_fields(tmp_path: Path):
    record = make_record(1).model_dump(mode="json")
    record["surprise"] = "drift"
    path = tmp_path / "bad.jsonl"
    path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="bad.jsonl:1"):
        load_legal_jsonl(path)


def test_load_legal_jsonl_rejects_a_missing_file(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="build_civil_code"):
        load_legal_jsonl(tmp_path / "missing.jsonl")


def test_vector_literal_round_trips_and_rejects_empty():
    assert vector_literal([0.0, 1.5, -2.25]) == "[0.0,1.5,-2.25]"
    with pytest.raises(ValueError, match="empty"):
        vector_literal([])


def test_verify_index_reports_no_broken_rows(tx: Connection):
    fake = FakeEmbedder()
    index_legal(tx, [make_record(1)], fake, embedding_model="fake-bge")
    index_case_chunks(
        tx, load_case_fixtures(FIXTURES, ["case_002"]), fake, embedding_model="fake-bge"
    )

    report = verify_index(tx, DIM)

    assert report["legal_missing_embeddings"] == 0
    assert report["case_missing_embeddings"] == 0
    assert report["legal_wrong_dimension"] == 0
    assert report["case_wrong_dimension"] == 0
    assert report["legal_approval_status"].get("PENDING_REVIEW", 0) >= 1
