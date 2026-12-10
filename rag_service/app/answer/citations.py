"""Turn retrieval hits into contract citations (MD §5.7).

The index stores string chunk ids and no law number/year, while the contract
wants UUIDs and official-source fields. This module bridges the two without
inventing anything: law number/year come from the corpus manifests, and UUIDs
are derived deterministically (uuid5) so the same chunk always gets the same id.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional
from uuid import NAMESPACE_URL, UUID, uuid5

from app.retrieval.search import CaseHit, LegalHit
from app.shared.enums.statuses import HighlightStatus
from app.shared.schemas.citations import CaseCitation, LegalCitation
from app.shared.schemas.documents import BBox, DocumentChunkReference
from app.shared.schemas.evidence import SourceLocation

_NS = uuid5(NAMESPACE_URL, "sanad:rag")


def stable_uuid(*parts: object) -> UUID:
    return uuid5(_NS, "|".join(str(p) for p in parts))


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


@dataclass(frozen=True)
class LegalSourceInfo:
    legal_source_id: str
    law_name: str
    law_number: str
    law_year: int
    corpus_version: str


def load_source_infos(processed_dir: Path) -> Dict[str, LegalSourceInfo]:
    """Read every ``*_manifest.json`` into a lookup keyed by legal_source_id."""
    infos: Dict[str, LegalSourceInfo] = {}
    for path in sorted(Path(processed_dir).glob("*_manifest.json")):
        m = json.loads(path.read_text(encoding="utf-8"))
        infos[m["legal_source_id"]] = LegalSourceInfo(
            legal_source_id=m["legal_source_id"],
            law_name=m["law_name"],
            law_number=str(m["law_number"]),
            law_year=int(m["law_year"]),
            corpus_version=m["corpus_version"],
        )
    return infos


def legal_citation_from_hit(
    hit: LegalHit,
    infos: Dict[str, LegalSourceInfo],
    relevance_score: Optional[float] = None,
) -> LegalCitation:
    """Build a LegalCitation. Raises KeyError for a source with no manifest:
    a citation we cannot fully describe must not be emitted."""
    info = infos[hit.legal_source_id]
    version = info.corpus_version
    return LegalCitation(
        citation_id=stable_uuid("citation", hit.chunk_id),
        source_id=stable_uuid("source", info.legal_source_id),
        law_name=info.law_name,
        law_number=info.law_number,
        law_year=info.law_year,
        article_number=str(hit.article_number),
        corpus_version=version,
        quoted_text=hit.content,
        source_reference=f"{info.legal_source_id}:v{version}#article-{hit.article_number}",
        official_pdf_page=hit.page_number,
        chunk_reference=DocumentChunkReference(
            chunk_id=stable_uuid("chunk", hit.chunk_id),
            version_id=stable_uuid("version", info.legal_source_id, version),
            document_id=stable_uuid("source", info.legal_source_id),
            page_number=hit.page_number,
            start_char_offset=0,
            end_char_offset=max(len(hit.content), 1),
        ),
        relevance_score=clamp01(hit.score if relevance_score is None else relevance_score),
    )


def case_citation_from_hit(
    hit: CaseHit,
    document_name: str,
    relevance_score: Optional[float] = None,
) -> CaseCitation:
    bbox = BBox(**hit.bbox) if hit.bbox else None
    highlight = HighlightStatus.AVAILABLE if bbox else HighlightStatus.UNAVAILABLE
    chunk_uuid = stable_uuid("chunk", hit.chunk_id)
    return CaseCitation(
        citation_id=stable_uuid("citation", hit.chunk_id),
        document_id=hit.document_id,
        version_id=hit.version_id,
        document_name=document_name,
        page_number=hit.page_number,
        chunk_id=chunk_uuid,
        quoted_text=hit.content,
        source_location=SourceLocation(
            document_id=hit.document_id,
            version_id=hit.version_id,
            page_number=hit.page_number,
            chunk_id=chunk_uuid,
            bbox=bbox,
            highlight_status=highlight,
        ),
        chunk_reference=DocumentChunkReference(
            chunk_id=chunk_uuid,
            version_id=hit.version_id,
            document_id=hit.document_id,
            page_number=hit.page_number,
            start_char_offset=hit.start_char,
            end_char_offset=hit.end_char,
            bbox=bbox,
            highlight_status=highlight,
        ),
        bbox=bbox,
        highlight_status=highlight,
        relevance_score=clamp01(hit.score if relevance_score is None else relevance_score),
    )
