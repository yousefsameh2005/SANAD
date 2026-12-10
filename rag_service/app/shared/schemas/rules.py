"""Consistency-rule defaults and name matching (unified schema section 20).

Everything here is additive to the earlier contracts: it supplies the shared
defaults the document asks every member to use, so two members implementing
independently produce the same decision.
"""

from __future__ import annotations

import re
from typing import Dict, Tuple
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.shared.enums.statuses import FindingSeverity, FindingType, NameMatchAlgorithm
from app.shared.schemas.common import ContractSchema

# 20.1 default severity per finding type (a rule may override, with a written
# justification in Finding.metadata).
DEFAULT_SEVERITY: Dict[FindingType, FindingSeverity] = {
    FindingType.DATE_CONFLICT: FindingSeverity.HIGH,
    FindingType.ID_DISCREPANCY: FindingSeverity.HIGH,
    FindingType.AMOUNT_CONFLICT: FindingSeverity.HIGH,
    FindingType.CONTRADICTORY_STATEMENT: FindingSeverity.HIGH,
    FindingType.NAME_MISMATCH: FindingSeverity.MEDIUM,
    FindingType.MISSING_CLAUSE: FindingSeverity.MEDIUM,
    FindingType.SUSPICIOUS_INCONSISTENCY: FindingSeverity.MEDIUM,
    FindingType.MISSING_INFORMATION: FindingSeverity.LOW,
    FindingType.OTHER: FindingSeverity.LOW,
}

# 20.2 proposed thresholds (tunable through rules_version).
NAME_MATCH_THRESHOLD = 0.92
NAME_REVIEW_FLOOR = 0.80

_DIACRITICS = re.compile("[\u064b-\u065f\u0670]")
_TATWEEL = "\u0640"
_ALEF_VARIANTS = str.maketrans({"\u0623": "\u0627", "\u0625": "\u0627", "\u0622": "\u0627"})
_YA_TA = str.maketrans({"\u0649": "\u064a", "\u0629": "\u0647"})
_SPACES = re.compile(r"\s+")


def normalize_arabic_name(name: str) -> str:
    """Section 20.2 pipeline: tatweel and diacritics out, alef variants to alef,
    alef-maqsura to ya, ta-marbuta to ha, whitespace collapsed and trimmed."""
    text = name.replace(_TATWEEL, "")
    text = _DIACRITICS.sub("", text)
    text = text.translate(_ALEF_VARIANTS).translate(_YA_TA)
    return _SPACES.sub(" ", text).strip()


def name_match_decision(similarity_score: float) -> Tuple[bool, bool]:
    """Return ``(is_match, needs_human_review)`` for a score (section 20.2 table)."""
    if not 0.0 <= similarity_score <= 1.0:
        raise ValueError("similarity_score must be within 0..1")
    if similarity_score >= NAME_MATCH_THRESHOLD:
        return True, False
    return False, similarity_score >= NAME_REVIEW_FLOOR


RULE_ID_RE = re.compile(r"^SANAD-CONS-[A-Z]+-\d{3}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")


def validate_rule_identity(rule_id: str, rule_version: str) -> None:
    """Section 20.3: ``SANAD-CONS-<AREA>-<NNN>`` and a semver ``rule_version``."""
    if not RULE_ID_RE.match(rule_id):
        raise ValueError("rule_id must look like SANAD-CONS-<AREA>-<NNN>")
    if not SEMVER_RE.match(rule_version):
        raise ValueError("rule_version must be semver (for example 1.0.0)")


class NameMatch(ContractSchema):
    """One traceable name comparison (FR-CONS-01, AT-04). It is evidence: it never
    replaces the source entity references."""

    left_entity_id: UUID
    right_entity_id: UUID
    algorithm: NameMatchAlgorithm
    similarity_score: float = Field(ge=0.0, le=1.0)
    normalized_left: str = Field(min_length=1)
    normalized_right: str = Field(min_length=1)
    threshold: float = Field(ge=0.0, le=1.0)
    is_match: bool

    @model_validator(mode="after")
    def validate_match(self) -> "NameMatch":
        if self.is_match and self.similarity_score < self.threshold:
            raise ValueError("is_match=True requires similarity_score >= threshold")
        if not self.is_match and self.similarity_score >= self.threshold:
            raise ValueError("is_match=False requires similarity_score < threshold")
        return self

    @field_validator("normalized_left", "normalized_right")
    @classmethod
    def already_normalized(cls, value: str) -> str:
        if normalize_arabic_name(value) != value:
            raise ValueError("normalized names must follow section 20.2 normalization")
        return value
