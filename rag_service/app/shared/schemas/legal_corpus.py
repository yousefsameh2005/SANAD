"""Legal corpus contracts (unified schema section 5.11, FR-RAG-01).

The statute side is not a case document: it has its own source and article
contracts so a citation can always resolve to an article, a corpus version and an
official location.
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import Field

from app.shared.enums.statuses import LegalSourceType
from app.shared.schemas.common import ContractSchema
from app.shared.schemas.documents import BBox

SHA256_PATTERN = r"^[0-9a-fA-F]{64}$"


class LegalSource(ContractSchema):
    legal_source_id: str = Field(min_length=1)
    law_name: str = Field(min_length=1)
    law_number: str = Field(min_length=1)
    law_year: int = Field(ge=1800, le=2200)
    source_type: LegalSourceType
    jurisdiction: str = Field(default="EG", min_length=2)
    corpus_version: str = Field(min_length=1)
    approval_status: Literal["APPROVED", "PENDING_REVIEW"]
    official_gazette_number: Optional[str] = None
    official_gazette_date: Optional[datetime] = None
    effective_date: Optional[datetime] = None
    amendment_info: Optional[str] = None
    source_url: Optional[str] = None
    offline_available: bool = False
    checksum_sha256: str = Field(pattern=SHA256_PATTERN)


class LegalArticle(ContractSchema):
    """Unique per ``(legal_source_id, corpus_version, article_number)``; a new
    ``corpus_version`` never mutates an older one."""

    legal_source_id: str = Field(min_length=1)
    corpus_version: str = Field(min_length=1)
    article_number: int = Field(gt=0)
    article_text: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    bbox: Optional[BBox] = None
    chunk_ids: List[UUID] = Field(default_factory=list)
    embedding_model: Optional[str] = None

    @property
    def key(self) -> tuple:
        return (self.legal_source_id, self.corpus_version, self.article_number)


def find_duplicate_articles(articles: List[LegalArticle]) -> List[tuple]:
    """Keys that appear more than once (the uniqueness rule of section 5.11)."""
    seen, dup = set(), []
    for article in articles:
        if article.key in seen:
            dup.append(article.key)
        seen.add(article.key)
    return dup
