"""Contract tests for Legal RAG ingestion (uses the real arbitration PDF, the smallest)."""
import json
import sys
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_ingest_case import HashEmbedder, conn  # noqa: E402,F401

from app.ingest.case_rag import IngestError  # noqa: E402
from app.ingest.legal_rag import ingest_legal  # noqa: E402
from app.shared.schemas.member4 import LegalRAGIngestInput  # noqa: E402

DATA = Path(r"D:\Graduation Project\Data")
PDF = "قانون التحكيم ف المواد المدنية والتجارية.pdf"
PROCESSED = Path(__file__).resolve().parents[1] / "data" / "processed" / "arbitration_articles.jsonl"
VERSION = "test-ingest-0"

needs_pdf = pytest.mark.skipif(not ((DATA / PDF).exists() and PROCESSED.exists()),
                               reason="source PDF or built corpus not available")


def make(path=PDF, number="27", year=1994, status="PENDING_REVIEW", job=None):
    return LegalRAGIngestInput(
        job_id=job or uuid4(), source_file_path=path, law_name="قانون التحكيم", law_number=number,
        law_year=year, corpus_version=VERSION, source_reference="test", approval_status=status)


@pytest.fixture(autouse=True)
def source_dir(monkeypatch):
    monkeypatch.setenv("LEGAL_SOURCE_DIR", str(DATA))


def cleanup(conn, inp):
    conn.execute("DELETE FROM legal_chunks WHERE corpus_version=%s", (VERSION,))
    conn.execute("DELETE FROM ingest_jobs WHERE job_id=%s", (inp.job_id,))
    conn.commit()


@needs_pdf
def test_ingest_matches_the_built_corpus_and_keeps_approval_status(conn):
    inp = make()
    try:
        out = ingest_legal(conn, HashEmbedder(), inp, embedding_model="test-hash")
        assert out.article_count == 58 and out.processing_status.value == "COMPLETED"
        rows = {r[0]: r[1] for r in conn.execute(
            "SELECT article_number, content FROM legal_chunks WHERE corpus_version=%s", (VERSION,))}
        built = {}
        for line in PROCESSED.read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            built[d["article_number"]] = d["article_text"]
        assert rows == built
        statuses = {r[0] for r in conn.execute(
            "SELECT approval_status FROM legal_chunks WHERE corpus_version=%s", (VERSION,))}
        assert statuses == {"PENDING_REVIEW"}
    finally:
        cleanup(conn, inp)


@needs_pdf
def test_same_job_is_idempotent(conn):
    inp = make()
    try:
        a = ingest_legal(conn, HashEmbedder(), inp, embedding_model="test-hash")
        b = ingest_legal(conn, HashEmbedder(), inp, embedding_model="test-hash")
        assert a == b
        assert conn.execute("SELECT count(*) FROM legal_chunks WHERE corpus_version=%s",
                            (VERSION,)).fetchone()[0] == 58
    finally:
        cleanup(conn, inp)


def test_unknown_law_is_refused(conn):
    with pytest.raises(IngestError) as e:
        ingest_legal(conn, HashEmbedder(), make(number="999", year=2001), embedding_model="t")
    assert e.value.code.value == "UNSUPPORTED_FORMAT"


@pytest.mark.parametrize("path,code", [
    ("../etc/passwd.pdf", "VALIDATION_ERROR"),
    ("..\\..\\Windows\\x.pdf", "VALIDATION_ERROR"),
    ("notes.txt", "UNSUPPORTED_FORMAT"),
    ("missing.pdf", "FILE_NOT_FOUND"),
])
def test_unsafe_or_missing_paths_are_refused(conn, path, code):
    with pytest.raises(IngestError) as e:
        ingest_legal(conn, HashEmbedder(), make(path=path), embedding_model="t")
    assert e.value.code.value == code


def test_unconfigured_source_dir_is_refused(conn, monkeypatch):
    monkeypatch.delenv("LEGAL_SOURCE_DIR")
    with pytest.raises(IngestError) as e:
        ingest_legal(conn, HashEmbedder(), make(), embedding_model="t")
    assert e.value.code.value == "FILE_NOT_FOUND"
