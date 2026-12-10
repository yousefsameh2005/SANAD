"""Legal RAG ingestion: ``LegalRAGIngestInput`` -> parse -> index -> output.

Parsing needs source-specific repairs (broken glyphs, reversed digits, split
words), so only statutes with a tested parser are accepted, identified by
(law_number, law_year). Any other law is refused with UNSUPPORTED_FORMAT rather
than parsed generically and indexed wrongly.

``source_file_path`` is read only from inside ``LEGAL_SOURCE_DIR`` (a mounted
folder); anything else is refused, so the endpoint cannot be used to read
arbitrary files. ``approval_status`` is taken from the caller: callers are
trusted by the service token, and there is no separate approval workflow yet.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Callable, Dict, List, Tuple
from uuid import NAMESPACE_URL, uuid5

from psycopg import Connection

from app.ingest.articles import LegalArticle, split_articles
from app.ingest.arbitration import read_arbitration_pdf, split_arbitration_articles
from app.ingest.case_rag import IngestError
from app.ingest.constitution import split_constitution_articles
from app.ingest.corpus import LegalSourceMeta, build_article_record
from app.ingest.pdf import read_pdf, read_pdf_repaired
from app.ingest.reflow import build_vocabulary, reflow_text
from app.shared.enums.statuses import ErrorCode, LegalSourceType, ProcessingStatus
from app.shared.schemas.member4 import LegalRAGIngestInput, LegalRAGIngestOutput
from app.store.indexer import LegalArticleRecord, index_legal

KIND = "LEGAL_RAG_INGESTION"


def _civil(path: Path) -> List[LegalArticle]:
    doc = read_pdf(path)
    vocab = build_vocabulary([doc.full_text])
    return [
        LegalArticle(a.number, reflow_text(a.text, vocab), a.page_start, a.page_end)
        for a in split_articles(doc)
    ]


def _constitution(path: Path) -> List[LegalArticle]:
    return split_constitution_articles(read_pdf_repaired(path, repair_lam_alef=True, fix_kaf=False))


def _arbitration(path: Path) -> List[LegalArticle]:
    return split_arbitration_articles(read_arbitration_pdf(path))


# (law_number, law_year) -> (source id, source type, parser)
KNOWN: Dict[Tuple[str, int], Tuple[str, LegalSourceType, Callable[[Path], List[LegalArticle]]]] = {
    ("131", 1948): ("civil_code_131_1948", LegalSourceType.CIVIL_CODE, _civil),
    ("2019", 2019): ("constitution_2019", LegalSourceType.CONSTITUTION, _constitution),
    ("27", 1994): ("arbitration_law_27_1994", LegalSourceType.OTHER_STATUTE, _arbitration),
}


def _resolve(path_text: str) -> Path:
    root = os.getenv("LEGAL_SOURCE_DIR")
    if not root:
        raise IngestError(ErrorCode.FILE_NOT_FOUND, "LEGAL_SOURCE_DIR is not configured")
    base = Path(root).resolve()
    path = (base / path_text).resolve()
    if base not in path.parents:
        raise IngestError(ErrorCode.VALIDATION_ERROR, "source_file_path is outside the allowed folder")
    if path.suffix.lower() != ".pdf":
        raise IngestError(ErrorCode.UNSUPPORTED_FORMAT, "only PDF sources are supported")
    if not path.is_file():
        raise IngestError(ErrorCode.FILE_NOT_FOUND, "source file not found")
    return path


def ingest_legal(
    conn: Connection, embedder, inp: LegalRAGIngestInput, *, embedding_model: str
) -> LegalRAGIngestOutput:
    started = time.perf_counter()
    done = conn.execute(
        "SELECT output FROM ingest_jobs WHERE job_id = %s AND kind = %s", (inp.job_id, KIND)
    ).fetchone()
    if done:
        return LegalRAGIngestOutput.model_validate(done[0])

    known = KNOWN.get((inp.law_number, inp.law_year))
    if known is None:
        raise IngestError(
            ErrorCode.UNSUPPORTED_FORMAT,
            f"no tested parser for law {inp.law_number}/{inp.law_year}",
        )
    source_id, source_type, parser = known
    path = _resolve(inp.source_file_path)
    try:
        articles = parser(path)
    except Exception as exc:  # noqa: BLE001
        raise IngestError(ErrorCode.EXTRACTION_EMPTY, f"could not parse source: {type(exc).__name__}") from exc
    if not articles:
        raise IngestError(ErrorCode.EXTRACTION_EMPTY, "no articles extracted")

    meta = LegalSourceMeta(
        legal_source_id=source_id, law_name=inp.law_name, law_number=inp.law_number,
        law_year=inp.law_year, source_type=source_type, corpus_version=inp.corpus_version,
    )
    records = [LegalArticleRecord.model_validate(build_article_record(meta, a)) for a in articles]
    try:
        index_legal(conn, records, embedder, embedding_model=embedding_model,
                    approval_status=inp.approval_status)
        output = LegalRAGIngestOutput(
            legal_document_id=uuid5(NAMESPACE_URL, f"sanad:legal:{source_id}"),
            version_id=uuid5(NAMESPACE_URL, f"sanad:legal:{source_id}:v{inp.corpus_version}"),
            chunk_count=len(records), article_count=len(records),
            processing_status=ProcessingStatus.COMPLETED,
            processing_duration_ms=int((time.perf_counter() - started) * 1000),
        )
        conn.execute(
            "INSERT INTO ingest_jobs (job_id, kind, status, output) VALUES (%s, %s, %s, %s::jsonb)",
            (inp.job_id, KIND, output.processing_status.value, json.dumps(output.model_dump(mode="json"))),
        )
        conn.commit()
        return output
    except Exception:
        conn.rollback()
        raise
