"""Tests for the pgvector schema.

These tests need the Docker database. If it is not reachable they skip instead
of failing, so the rest of the suite stays runnable offline.
"""

from __future__ import annotations

import json
import uuid
from typing import Iterator

import psycopg
import pytest
from psycopg import Connection

from app.store.db import connect, embedding_dim, ensure_schema, schema_sql

# Writes use a dedicated source/version so they never collide with the real
# Civil Code index (which exists once `scripts/index_corpora.py` has run).
TEST_SOURCE = "test_schema_source"
TEST_VERSION = "0.0.1"


@pytest.fixture(scope="module")
def conn() -> Iterator[Connection]:
    try:
        connection = connect(timeout=3)
    except Exception as exc:  # noqa: BLE001 - any connection failure means skip
        pytest.skip(f"PostgreSQL is not available: {exc}")
    ensure_schema(connection)
    yield connection
    connection.close()


@pytest.fixture()
def tx(conn: Connection) -> Iterator[Connection]:
    """Run each write test in a transaction that is always rolled back."""
    conn.rollback()
    try:
        yield conn
    finally:
        conn.rollback()


def vector_literal(dimension: int) -> str:
    return "[" + ",".join(["0"] * dimension) + "]"


def test_schema_sql_uses_the_configured_dimension():
    assert f"vector({embedding_dim()})" in schema_sql()


def test_tables_exist(conn: Connection):
    row = conn.execute(
        "SELECT to_regclass('public.legal_chunks'), to_regclass('public.case_chunks')"
    ).fetchone()
    assert row == ("legal_chunks", "case_chunks")


def test_embedding_columns_use_the_configured_dimension(conn: Connection):
    rows = conn.execute(
        """
        SELECT c.relname, format_type(a.atttypid, a.atttypmod)
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        WHERE c.relname IN ('legal_chunks', 'case_chunks')
          AND a.attname = 'embedding'
        ORDER BY c.relname
        """
    ).fetchall()
    expected = f"vector({embedding_dim()})"
    assert rows == [("case_chunks", expected), ("legal_chunks", expected)]


def test_indexes_exist(conn: Connection):
    names = [
        "legal_chunks_embedding_idx",
        "legal_chunks_tsv_idx",
        "legal_chunks_source_idx",
        "case_chunks_scope_idx",
        "case_chunks_embedding_idx",
        "case_chunks_tsv_idx",
    ]
    for name in names:
        assert conn.execute("SELECT to_regclass(%s)", (f"public.{name}",)).fetchone() == (
            name,
        )


def test_legal_chunk_round_trip(tx: Connection):
    chunk_id = f"test-legal-{uuid.uuid4()}"
    tx.execute(
        """
        INSERT INTO legal_chunks (
            chunk_id, legal_source_id, corpus_version, source_type, law_name,
            article_number, content, page_number, page_end, embedding,
            embedding_model
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector, %s)
        """,
        (
            chunk_id,
            TEST_SOURCE,
            TEST_VERSION,
            "CIVIL_CODE",
            "القانون المدني",
            147,
            "المادة 147: العقد شريعة المتعاقدين",
            10,
            10,
            vector_literal(embedding_dim()),
            "bge-m3",
        ),
    )
    row = tx.execute(
        """
        SELECT legal_source_id, article_number, page_number, embedding_model,
               approval_status
        FROM legal_chunks WHERE chunk_id = %s
        """,
        (chunk_id,),
    ).fetchone()
    assert row == (
        TEST_SOURCE,
        147,
        10,
        "bge-m3",
        "PENDING_REVIEW",
    )


def test_invalid_legal_approval_status_is_rejected(tx: Connection):
    with pytest.raises(psycopg.errors.CheckViolation):
        with tx.transaction():
            tx.execute(
                """
                INSERT INTO legal_chunks (
                    chunk_id, legal_source_id, corpus_version, source_type,
                    law_name, article_number, content, page_number, page_end,
                    approval_status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    f"test-approval-{uuid.uuid4()}",
                    TEST_SOURCE,
                    TEST_VERSION,
                    "CIVIL_CODE",
                    "القانون المدني",
                    148,
                    "نص",
                    1,
                    1,
                    "MAYBE",
                ),
            )


def test_case_chunk_round_trip(tx: Connection):
    chunk_id = f"test-case-{uuid.uuid4()}"
    organization_id = uuid.uuid4()
    case_id = uuid.uuid4()
    document_id = uuid.uuid4()
    version_id = uuid.uuid4()
    bbox = {"x": 0.08, "y": 0.07, "width": 0.84, "height": 0.026}
    tx.execute(
        """
        INSERT INTO case_chunks (
            chunk_id, organization_id, case_id, document_id, version_id,
            document_type, chunk_type, content, page_number, start_char,
            end_char, bbox, section_title, clause_label
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
        """,
        (
            chunk_id,
            organization_id,
            case_id,
            document_id,
            version_id,
            "SALE_CONTRACT",
            "CLAUSE",
            "البند الخامس: في حال تأخر المشتري عن السداد",
            2,
            231,
            393,
            json.dumps(bbox),
            "عقد بيع ابتدائي",
            "البند الخامس",
        ),
    )
    row = tx.execute(
        """
        SELECT organization_id, case_id, chunk_type, bbox, clause_label
        FROM case_chunks WHERE chunk_id = %s
        """,
        (chunk_id,),
    ).fetchone()
    assert row[0] == organization_id
    assert row[1] == case_id
    assert row[2] == "CLAUSE"
    assert row[3] == bbox
    assert row[4] == "البند الخامس"


def test_wrong_embedding_dimension_is_rejected(tx: Connection):
    with pytest.raises(psycopg.Error):
        with tx.transaction():
            tx.execute(
                """
                INSERT INTO legal_chunks (
                    chunk_id, legal_source_id, corpus_version, source_type,
                    law_name, article_number, content, page_number, page_end,
                    embedding
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                """,
                (
                    f"test-bad-{uuid.uuid4()}",
                    TEST_SOURCE,
                    TEST_VERSION,
                    "CIVIL_CODE",
                    "القانون المدني",
                    999,
                    "نص",
                    1,
                    1,
                    "[0.1,0.2]",
                ),
            )


def test_duplicate_article_identity_is_rejected(tx: Connection):
    base = (
        TEST_SOURCE,
        TEST_VERSION,
        "CIVIL_CODE",
        "القانون المدني",
        147,
        "نص مكرر",
        1,
        1,
    )
    sql = """
        INSERT INTO legal_chunks (
            chunk_id, legal_source_id, corpus_version, source_type, law_name,
            article_number, content, page_number, page_end
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    tx.execute(sql, (f"test-first-{uuid.uuid4()}", *base))
    with pytest.raises(psycopg.errors.UniqueViolation):
        with tx.transaction():
            tx.execute(sql, (f"test-second-{uuid.uuid4()}", *base))


def test_arabic_lexical_index_is_generated(tx: Connection):
    chunk_id = f"test-lexical-{uuid.uuid4()}"
    tx.execute(
        """
        INSERT INTO legal_chunks (
            chunk_id, legal_source_id, corpus_version, source_type, law_name,
            article_number, content, page_number, page_end
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            chunk_id,
            TEST_SOURCE,
            TEST_VERSION,
            "CIVIL_CODE",
            "القانون المدني",
            148,
            "العقد شريعة المتعاقدين",
            1,
            1,
        ),
    )
    matched = tx.execute(
        """
        SELECT content_tsv @@ plainto_tsquery('simple', %s)
        FROM legal_chunks WHERE chunk_id = %s
        """,
        ("العقد", chunk_id),
    ).fetchone()
    assert matched == (True,)
