"""Case RAG ingestion: ``CaseRAGIngestInput`` -> index rows -> ``CaseRAGIngestOutput``.

Member 1 owns chunking (contract ADR-05): this service indexes the chunks it is
given and never reads another member's tables. What it adds is checking and
storage:

* the contract validators already reject unauthorized versions, pending
  entities and stale findings; here we also check chunk offsets against the page
  text and refuse chunk ids that already belong to another tenant or case;
* a document's new version supersedes that document's old chunks only;
* the same ``job_id`` returns the stored result instead of indexing twice.

Citations point at page + character offsets. A bbox is stored only if the
chunk carries a valid one in ``metadata["bbox"]``.

Approved entities become short ENTITY chunks ("field: value") and non-dismissed
verified findings become FINDING chunks ("title: description"), each cited at the
page (and bbox) of its source. ``approved_evidence`` is validated but not indexed
separately: entities and findings already carry their evidence references.
"""

from __future__ import annotations

import json
import time
from typing import Dict, List, Optional

from psycopg import Connection

from app.ingest.case_chunks import (
    CHUNK_CLAUSE,
    CHUNK_ENTITY,
    CHUNK_FINDING,
    CHUNK_PAGE,
    CHUNK_SECTION,
    CaseChunk,
    clause_label,
)
from app.shared.enums.statuses import ErrorCode, ProcessingStatus
from app.shared.schemas.documents import BBox, DocumentChunk
from app.shared.schemas.member4 import CaseRAGIngestInput, CaseRAGIngestOutput
from app.store.indexer import index_case_chunks

KIND = "CASE_RAG_INGESTION"
_VALID_TYPES = {CHUNK_CLAUSE, CHUNK_SECTION, CHUNK_PAGE}


class IngestError(Exception):
    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _bbox(raw) -> Optional[BBox]:
    if not raw:
        return None
    try:
        return BBox(**raw)
    except Exception:  # noqa: BLE001 - a malformed optional bbox is dropped, not fatal
        return None


def _to_case_chunk(inp: CaseRAGIngestInput, chunk: DocumentChunk) -> CaseChunk:
    meta = chunk.metadata or {}
    label = meta.get("clause_label") or clause_label(chunk.content)
    kind = meta.get("chunk_type")
    if kind not in _VALID_TYPES:
        kind = CHUNK_CLAUSE if label else CHUNK_PAGE
    return CaseChunk(
        chunk_id=str(chunk.id),
        organization_id=inp.organization_id,
        case_id=inp.case_id,
        document_id=chunk.document_id,
        version_id=chunk.version_id,
        document_type=str(meta.get("document_type") or "UNKNOWN"),
        chunk_type=kind,
        content=chunk.content,
        page_number=chunk.page_start,
        start_char=chunk.start_char_offset,
        end_char=chunk.end_char_offset,
        bbox=_bbox(meta.get("bbox")),
        section_title=meta.get("section_title"),
        clause_label=label,
        document_name=meta.get("document_name"),
    )


def _entity_chunk(inp: CaseRAGIngestInput, e) -> CaseChunk:
    text = f"{e.field_key}: {e.value}"
    return CaseChunk(
        chunk_id=str(e.id), organization_id=inp.organization_id, case_id=inp.case_id,
        document_id=e.document_id, version_id=e.version_id,
        document_type=str(e.metadata.get("document_type") or "UNKNOWN"),
        chunk_type=CHUNK_ENTITY, content=text, page_number=e.page_number,
        start_char=0, end_char=len(text), bbox=e.bbox, section_title=None,
        clause_label=None, document_name=e.metadata.get("document_name"),
    )


def _finding_chunk(inp: CaseRAGIngestInput, f, allowed) -> CaseChunk:
    loc = f.evidence_references[0].source_location
    for ref in f.evidence_references:
        if (ref.source_location.document_id, ref.source_location.version_id) not in allowed:
            raise IngestError(ErrorCode.VALIDATION_ERROR,
                              f"finding {f.id} cites an unauthorized document version")
    text = f"{f.title}: {f.description}"
    return CaseChunk(
        chunk_id=str(f.id), organization_id=inp.organization_id, case_id=inp.case_id,
        document_id=loc.document_id, version_id=loc.version_id,
        document_type="FINDING", chunk_type=CHUNK_FINDING, content=text,
        page_number=loc.page_number, start_char=0, end_char=len(text), bbox=loc.bbox,
        section_title=None, clause_label=None, document_name=f.metadata.get("document_name"),
    )


def _check_offsets(inp: CaseRAGIngestInput) -> None:
    pages: Dict[tuple, int] = {
        (p.document_id, p.version_id, p.page_number): len(p.raw_text or p.text)
        for p in inp.page_texts
    }
    for chunk in inp.chunks:
        if chunk.page_start != chunk.page_end:
            continue  # offsets of a multi-page chunk are not tied to one page
        length = pages.get((chunk.document_id, chunk.version_id, chunk.page_start))
        if length and chunk.end_char_offset > length:
            raise IngestError(
                ErrorCode.VALIDATION_ERROR,
                f"chunk {chunk.id} ends at {chunk.end_char_offset} but page "
                f"{chunk.page_start} has only {length} characters",
            )


def _check_tenant(conn: Connection, inp: CaseRAGIngestInput, ids: List[str]) -> None:
    clash = conn.execute(
        """
        SELECT 1 FROM case_chunks
        WHERE chunk_id = ANY(%s) AND (organization_id <> %s OR case_id <> %s)
        LIMIT 1
        """,
        (ids, inp.organization_id, inp.case_id),
    ).fetchone()
    if clash:
        raise IngestError(
            ErrorCode.CROSS_TENANT_ACCESS_DENIED,
            "a chunk id already belongs to another organization or case",
        )


def ingest_case(
    conn: Connection, embedder, inp: CaseRAGIngestInput, *, embedding_model: str
) -> CaseRAGIngestOutput:
    """Index one ingest payload atomically. Commits on success, rolls back on error."""
    started = time.perf_counter()
    done = conn.execute(
        "SELECT output FROM ingest_jobs WHERE job_id = %s AND kind = %s", (inp.job_id, KIND)
    ).fetchone()
    if done:
        return CaseRAGIngestOutput.model_validate(done[0])

    try:
        _check_offsets(inp)
        chunks = [_to_case_chunk(inp, c) for c in inp.chunks]
        allowed = {(a.document_id, a.document_version_id) for a in inp.authorized_document_versions}
        entity_chunks = [_entity_chunk(inp, e) for e in inp.approved_entities]
        finding_chunks = [
            _finding_chunk(inp, f, allowed)
            for f in inp.verified_findings
            if getattr(f.review_status, "value", f.review_status) != "DISMISSED"
        ]
        chunks += entity_chunks + finding_chunks
        _check_tenant(conn, inp, [c.chunk_id for c in chunks])
        index_case_chunks(conn, chunks, embedder, embedding_model=embedding_model, prune="documents")
        output = CaseRAGIngestOutput(
            case_document_count=len({c.document_id for c in chunks}),
            chunk_count=len(chunks) - len(entity_chunks) - len(finding_chunks),
            entity_count=len(entity_chunks),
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


# ---------------------------------------------------------------------------
# Deleting a document from a case index
# ---------------------------------------------------------------------------
from uuid import UUID  # noqa: E402

from pydantic import model_validator  # noqa: E402

from app.shared.schemas.auth import AuthContext  # noqa: E402
from app.shared.schemas.common import ContractSchema  # noqa: E402


class CaseDocumentDeleteRequest(ContractSchema):
    """Service-local request (not part of the shared contract yet)."""

    organization_id: UUID
    case_id: UUID
    document_id: UUID
    auth_context: AuthContext

    @model_validator(mode="after")
    def _scope(self) -> "CaseDocumentDeleteRequest":
        ctx = self.auth_context
        if ctx.organization_id != self.organization_id or ctx.case_id != self.case_id:
            raise ValueError("auth_context must match organization_id and case_id")
        if not ctx.case_membership_verified:
            raise ValueError("auth_context.case_membership_verified must be True")
        return self


class CaseDocumentDeleteResult(ContractSchema):
    document_id: UUID
    deleted_chunks: int


def delete_case_document(conn: Connection, req: CaseDocumentDeleteRequest) -> CaseDocumentDeleteResult:
    """Remove every indexed chunk (all versions, entities, findings) of one document.

    Scoped by organization and case in SQL, so a document id from another case
    deletes nothing. Idempotent: deleting twice returns 0 the second time.
    """
    try:
        deleted = conn.execute(
            "DELETE FROM case_chunks WHERE organization_id = %s AND case_id = %s AND document_id = %s",
            (req.organization_id, req.case_id, req.document_id),
        ).rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return CaseDocumentDeleteResult(document_id=req.document_id, deleted_chunks=deleted)
