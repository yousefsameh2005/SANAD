"""Parties registry (unified schema section 5.10, FR-EXT-02)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.shared.enums.statuses import EntityRole, ReviewStatus
from app.shared.schemas.common import IDMixin
from app.shared.schemas.rules import normalize_arabic_name

_NATIONAL_ID_RE = re.compile(r"^[23]\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{2}\d{4}\d$")


def is_valid_national_id(value: str) -> bool:
    """14 digits: century digit 2 or 3, valid month and day, governorate, serial."""
    return bool(_NATIONAL_ID_RE.match(value))


class Party(IDMixin):
    """A party is per case, never global. A ``canonical_name`` change is audited
    (``PARTY_UPDATE``) and marks dependent findings ``STALE``."""

    organization_id: UUID
    case_id: UUID
    canonical_name: str = Field(min_length=1)
    normalized_name: str = Field(min_length=1)
    national_id: Optional[str] = None
    role: EntityRole
    source_entity_ids: List[UUID] = Field(min_length=1)
    source_document_ids: List[UUID] = Field(min_length=1)
    match_confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus = ReviewStatus.PENDING
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("national_id")
    @classmethod
    def valid_national_id(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not is_valid_national_id(value):
            raise ValueError("national_id must be a valid 14-digit Egyptian national ID")
        return value

    @model_validator(mode="after")
    def normalized_matches_canonical(self) -> "Party":
        if self.normalized_name != normalize_arabic_name(self.canonical_name):
            raise ValueError("normalized_name must equal the section 20.2 normalization of canonical_name")
        return self
