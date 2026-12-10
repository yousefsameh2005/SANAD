"""Load the built corpora into pgvector, idempotently.

Two rules drive this module:

1. **Replace the scope, not the table.** Re-indexing one case must not touch
   other cases, and re-indexing one statute must not touch other statutes.
   Stale rows *inside the same scope* are deleted; everything else is kept.
2. **No hidden commits.** The caller owns the transaction. The CLI wraps the
   whole load in one transaction, and tests can roll everything back.

Embedding is injected (`embedder`), so the loader can be tested without Ollama.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple
from uuid import UUID

from pydantic import Field, model_validator
from psycopg import Connection

from app.ingest.case_chunks import CaseChunk, build_case_chunks
from app.shared.enums.statuses import CorpusType, LegalSourceType
from app.shared.schemas.common import BaseSchema
from app.shared.schemas.member1 import Member1Output

VALID_APPROVAL_STATUSES = {"APPROVED", "PENDING_REVIEW"}


# ---------------------------------------------------------------------------
# Input contracts
# ---------------------------------------------------------------------------
class LegalArticleRecord(BaseSchema):
    """One line of `data/processed/civil_code_articles.jsonl`.

    This mirrors `app.ingest.corpus.RECORD_FIELDS`; `extra="forbid"` (inherited)
    means the builder and the loader cannot drift silently.
    """

    corpus_type: str = Field(pattern=r"^LEGAL$")
    legal_source_id: str = Field(min_length=1)
    source_type: LegalSourceType
    law_name: str = Field(min_length=1)
    law_number: str = Field(min_length=1)
    law_year: int = Field(ge=1800, le=2200)
    corpus_version: str = Field(min_length=1)
    article_number: int = Field(gt=0)
    article_text: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    page_end: int = Field(ge=1)
    chunk_id: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_pages(self) -> "LegalArticleRecord":
        if self.page_end < self.page_number:
            raise ValueError("page_end must be >= page_number")
        return self


@dataclass(frozen=True)
class IndexStats:
    inserted: int = 0
    updated: int = 0
    deleted: int = 0
    total: int = 0

    def __add__(self, other: "IndexStats") -> "IndexStats":
        return IndexStats(
            inserted=self.inserted + other.inserted,
            updated=self.updated + other.updated,
            deleted=self.deleted + other.deleted,
            total=self.total + other.total,
        )


# ---------------------------------------------------------------------------
# Loading inputs
# ---------------------------------------------------------------------------
def load_legal_jsonl(path: str | Path) -> List[LegalArticleRecord]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"legal corpus not found: {path} (run scripts/build_civil_code.py)"
        )

    records: List[LegalArticleRecord] = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                record = LegalArticleRecord.model_validate_json(line)
            except Exception as exc:  # pydantic.ValidationError
                raise ValueError(f"{path.name}:{line_number}: {exc}") from exc
            if record.corpus_type != CorpusType.LEGAL.value:
                raise ValueError(
                    f"{path.name}:{line_number}: expected LEGAL, got {record.corpus_type}"
                )
            records.append(record)

    if not records:
        raise ValueError(f"no records in {path}")
    return records


def load_case_fixtures(
    fixtures_dir: str | Path, case_keys: Iterable[str]
) -> List[CaseChunk]:
    """Build chunks for the named fixture cases.

    `organization_id` and `case_id` come from `case.json`, which is fixture
    metadata -- never from the OCR output itself.
    """
    fixtures_dir = Path(fixtures_dir)
    chunks: List[CaseChunk] = []

    for case_key in case_keys:
        case_dir = fixtures_dir / case_key
        manifest_path = case_dir / "case.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"missing fixture manifest: {manifest_path}")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        organization_id = UUID(manifest["organization_id"])
        case_id = UUID(manifest["case_id"])

        for item in manifest["documents"]:
            raw = json.loads((case_dir / item["path"]).read_text(encoding="utf-8"))
            document = Member1Output.model_validate(raw)
            chunks.extend(
                build_case_chunks(
                    document, organization_id=organization_id, case_id=case_id
                )
            )

    if not chunks:
        raise ValueError("no case chunks built from the given fixtures")
    return chunks


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------
LEGAL_UPSERT = """
INSERT INTO legal_chunks (
    chunk_id, legal_source_id, corpus_version, source_type, law_name,
    article_number, content, page_number, page_end, approval_status,
    embedding, embedding_model
) VALUES (
    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector, %s
)
ON CONFLICT (chunk_id) DO UPDATE SET
    legal_source_id = EXCLUDED.legal_source_id,
    corpus_version  = EXCLUDED.corpus_version,
    source_type     = EXCLUDED.source_type,
    law_name        = EXCLUDED.law_name,
    article_number  = EXCLUDED.article_number,
    content         = EXCLUDED.content,
    page_number     = EXCLUDED.page_number,
    page_end        = EXCLUDED.page_end,
    approval_status = EXCLUDED.approval_status,
    embedding       = EXCLUDED.embedding,
    embedding_model = EXCLUDED.embedding_model
"""

CASE_UPSERT = """
INSERT INTO case_chunks (
    chunk_id, organization_id, case_id, document_id, version_id,
    document_type, chunk_type, content, page_number, start_char, end_char,
    bbox, section_title, clause_label, embedding, embedding_model, document_name
) VALUES (
    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s,
    %s::vector, %s, %s
)
ON CONFLICT (chunk_id) DO UPDATE SET
    organization_id = EXCLUDED.organization_id,
    case_id         = EXCLUDED.case_id,
    document_id     = EXCLUDED.document_id,
    version_id      = EXCLUDED.version_id,
    document_type   = EXCLUDED.document_type,
    chunk_type      = EXCLUDED.chunk_type,
    content         = EXCLUDED.content,
    page_number     = EXCLUDED.page_number,
    start_char      = EXCLUDED.start_char,
    end_char        = EXCLUDED.end_char,
    bbox            = EXCLUDED.bbox,
    section_title   = EXCLUDED.section_title,
    clause_label    = EXCLUDED.clause_label,
    embedding       = EXCLUDED.embedding,
    embedding_model = EXCLUDED.embedding_model,
    document_name   = EXCLUDED.document_name
"""


def vector_literal(vector: Sequence[float]) -> str:
    """Format a float sequence for a `%s::vector` cast."""
    if not vector:
        raise ValueError("cannot store an empty embedding")
    return "[" + ",".join(repr(float(value)) for value in vector) + "]"


# ---------------------------------------------------------------------------
# Indexing
# ---------------------------------------------------------------------------
def _group_legal(
    records: Sequence[LegalArticleRecord],
) -> Dict[Tuple[str, str], List[LegalArticleRecord]]:
    groups: Dict[Tuple[str, str], List[LegalArticleRecord]] = {}
    for record in records:
        groups.setdefault(
            (record.legal_source_id, record.corpus_version), []
        ).append(record)
    return groups


def index_legal(
    conn: Connection,
    records: Sequence[LegalArticleRecord],
    embedder,
    *,
    embedding_model: str,
    approval_status: str = "PENDING_REVIEW",
) -> IndexStats:
    """Upsert one or more statute editions; delete rows that left the scope."""
    if not records:
        return IndexStats()
    if approval_status not in VALID_APPROVAL_STATUSES:
        raise ValueError(
            f"approval_status must be one of {sorted(VALID_APPROVAL_STATUSES)}"
        )

    stats = IndexStats()
    for (source_id, version), group in _group_legal(records).items():
        ids = [record.chunk_id for record in group]
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate chunk ids for {source_id} v{version}")

        existing = {
            row[0]
            for row in conn.execute(
                """
                SELECT chunk_id FROM legal_chunks
                WHERE legal_source_id = %s AND corpus_version = %s
                """,
                (source_id, version),
            ).fetchall()
        }

        vectors = embedder.embed_texts([record.article_text for record in group])
        rows = [
            (
                record.chunk_id,
                record.legal_source_id,
                record.corpus_version,
                record.source_type.value,
                record.law_name,
                record.article_number,
                record.article_text,
                record.page_number,
                record.page_end,
                approval_status,
                vector_literal(vector),
                embedding_model,
            )
            for record, vector in zip(group, vectors)
        ]
        with conn.cursor() as cursor:
            cursor.executemany(LEGAL_UPSERT, rows)

        incoming = set(ids)
        deleted = conn.execute(
            """
            DELETE FROM legal_chunks
            WHERE legal_source_id = %s AND corpus_version = %s
              AND NOT (chunk_id = ANY(%s))
            """,
            (source_id, version, ids),
        ).rowcount

        stats += IndexStats(
            inserted=len(incoming - existing),
            updated=len(incoming & existing),
            deleted=deleted,
            total=len(incoming),
        )
    return stats


def _group_case(
    chunks: Sequence[CaseChunk],
) -> Dict[Tuple[UUID, UUID], List[CaseChunk]]:
    groups: Dict[Tuple[UUID, UUID], List[CaseChunk]] = {}
    for chunk in chunks:
        groups.setdefault((chunk.organization_id, chunk.case_id), []).append(chunk)
    return groups


def index_case_chunks(
    conn: Connection,
    chunks: Sequence[CaseChunk],
    embedder,
    *,
    embedding_model: str,
    prune: str = "case",
) -> IndexStats:
    """Upsert case chunks per (organization, case).

    ``prune="case"`` deletes every row of the case that is not incoming (full
    rebuild, used by the fixture CLI). ``prune="documents"`` deletes only rows of
    the *documents present in this batch* that are not incoming, so ingesting one
    document's new version supersedes its old chunks without touching the case's
    other documents.
    """
    if prune not in ("case", "documents"):
        raise ValueError("prune must be 'case' or 'documents'")
    if not chunks:
        return IndexStats()

    stats = IndexStats()
    for (organization_id, case_id), group in _group_case(chunks).items():
        ids = [chunk.chunk_id for chunk in group]
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate chunk ids for case {case_id}")

        existing = {
            row[0]
            for row in conn.execute(
                """
                SELECT chunk_id FROM case_chunks
                WHERE organization_id = %s AND case_id = %s
                """,
                (organization_id, case_id),
            ).fetchall()
        }

        vectors = embedder.embed_texts([chunk.content for chunk in group])
        rows = [
            (
                chunk.chunk_id,
                chunk.organization_id,
                chunk.case_id,
                chunk.document_id,
                chunk.version_id,
                chunk.document_type,
                chunk.chunk_type,
                chunk.content,
                chunk.page_number,
                chunk.start_char,
                chunk.end_char,
                json.dumps(chunk.bbox.model_dump(mode="json"))
                if chunk.bbox is not None
                else None,
                chunk.section_title,
                chunk.clause_label,
                vector_literal(vector),
                embedding_model,
                chunk.document_name,
            )
            for chunk, vector in zip(group, vectors)
        ]
        with conn.cursor() as cursor:
            cursor.executemany(CASE_UPSERT, rows)

        incoming = set(ids)
        if prune == "case":
            deleted = conn.execute(
                """
                DELETE FROM case_chunks
                WHERE organization_id = %s AND case_id = %s
                  AND NOT (chunk_id = ANY(%s))
                """,
                (organization_id, case_id, ids),
            ).rowcount
        else:
            deleted = conn.execute(
                """
                DELETE FROM case_chunks
                WHERE organization_id = %s AND case_id = %s
                  AND document_id = ANY(%s)
                  AND NOT (chunk_id = ANY(%s))
                """,
                (organization_id, case_id, list({c.document_id for c in group}), ids),
            ).rowcount

        stats += IndexStats(
            inserted=len(incoming - existing),
            updated=len(incoming & existing),
            deleted=deleted,
            total=len(incoming),
        )
    return stats


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------
def verify_index(conn: Connection, dimension: int) -> Dict[str, object]:
    row = conn.execute(
        """
        SELECT
            (SELECT count(*) FROM legal_chunks),
            (SELECT count(*) FROM legal_chunks WHERE embedding IS NULL),
            (SELECT count(*) FROM legal_chunks
             WHERE embedding IS NOT NULL AND vector_dims(embedding) <> %s),
            (SELECT count(*) FROM case_chunks),
            (SELECT count(*) FROM case_chunks WHERE embedding IS NULL),
            (SELECT count(*) FROM case_chunks
             WHERE embedding IS NOT NULL AND vector_dims(embedding) <> %s)
        """,
        (dimension, dimension),
    ).fetchone()

    approvals = dict(
        conn.execute(
            """
            SELECT approval_status, count(*) FROM legal_chunks
            GROUP BY approval_status ORDER BY approval_status
            """
        ).fetchall()
    )

    return {
        "legal": row[0],
        "legal_missing_embeddings": row[1],
        "legal_wrong_dimension": row[2],
        "case": row[3],
        "case_missing_embeddings": row[4],
        "case_wrong_dimension": row[5],
        "legal_approval_status": approvals,
    }


def verify_or_raise(conn: Connection, dimension: int) -> Dict[str, object]:
    report = verify_index(conn, dimension)
    if report["legal_missing_embeddings"] or report["case_missing_embeddings"]:
        raise RuntimeError(f"rows without embeddings: {report}")
    if report["legal_wrong_dimension"] or report["case_wrong_dimension"]:
        raise RuntimeError(f"rows with the wrong embedding dimension: {report}")
    return report
