"""Shape split articles into the corpus records used by later phases.

The record layout follows Section 5.11 of `SANAD_UNIFIED_SCHEMA_v1.0.md`:
one `LegalArticle` per line, always carrying its source identity, corpus
version, page range, and a stable chunk id.

Keeping this out of the build script makes the record contract testable
without reading a 100-page PDF.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Sequence, Set, Tuple

from app.ingest.articles import LegalArticle
from app.shared.enums.statuses import CorpusType, LegalSourceType


@dataclass(frozen=True)
class LegalSourceMeta:
    """Identity of one statute edition (the `LegalSource` contract, flattened)."""

    legal_source_id: str
    law_name: str
    law_number: str
    law_year: int
    source_type: LegalSourceType
    corpus_version: str


# Field order is the on-disk order. Add fields only at the end (additive-only).
RECORD_FIELDS: Tuple[str, ...] = (
    "corpus_type",
    "legal_source_id",
    "source_type",
    "law_name",
    "law_number",
    "law_year",
    "corpus_version",
    "article_number",
    "article_text",
    "page_number",
    "page_end",
    "chunk_id",
)


def article_chunk_id(meta: LegalSourceMeta, article_number: int) -> str:
    """Stable id: same source + version + number always maps to one chunk."""
    return (
        f"{meta.legal_source_id}:v{meta.corpus_version}:"
        f"art-{article_number:04d}"
    )


def build_article_record(meta: LegalSourceMeta, article: LegalArticle) -> Dict[str, object]:
    """Build one JSONL-ready record for a single article."""
    return {
        "corpus_type": CorpusType.LEGAL.value,
        "legal_source_id": meta.legal_source_id,
        "source_type": meta.source_type.value,
        "law_name": meta.law_name,
        "law_number": meta.law_number,
        "law_year": meta.law_year,
        "corpus_version": meta.corpus_version,
        "article_number": article.number,
        "article_text": article.text,
        "page_number": article.page_start,
        "page_end": article.page_end,
        "chunk_id": article_chunk_id(meta, article.number),
    }


def repealed_numbers(ranges: Iterable[Tuple[int, int]]) -> Set[int]:
    """Expand `(first, last)` ranges into the set of repealed numbers."""
    numbers: Set[int] = set()
    for first, last in ranges:
        numbers.update(range(first, last + 1))
    return numbers


def missing_article_numbers(
    present: Sequence[int],
    repealed: Set[int],
    highest: int,
) -> List[int]:
    """Numbers up to `highest` that are neither extracted nor repealed.

    A non-empty result means the source lost an article; it must be reported,
    never silently filled in.
    """
    present_set = set(present)
    return [
        number
        for number in range(1, highest + 1)
        if number not in present_set and number not in repealed
    ]
