"""Golden-set contract for retrieval and answering evaluation.

A golden question states what a correct answer must be grounded in, not the
exact wording of the answer. That keeps the set usable when prompts change:

- `expected.articles`      article numbers in the question's statute.
- `expected.documents`     case fixture filenames that must be retrieved.
- `expected.clauses`       clause labels ("البند الخامس") that must appear.
- `legal_facts`            literal facts that must appear in those articles.
- `case_facts`             literal facts that must appear in those documents.
- `answer_polarity`        YES/NO stance for yes/no questions (answer evaluation).
- `must_not_contain`       facts that would mean leakage or hallucination.
- `abstention`             the correct refusal code when no evidence exists.

`GoldenSet.source_for(question)` picks the statute: a question-level
`legal_source_id` wins, otherwise the set-level default (the Civil Code).

Facts are split per side so a hybrid question can be graded on both tracks
independently, instead of accepting a legal fact that only appears in the case
document (or the reverse).

An abstention question must not declare expected evidence: if it did, the
metric could not tell refusal apart from a lucky hit.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from app.shared.enums.statuses import AbstentionCode

Track = Literal["LEGAL", "CASE", "HYBRID"]


class ExpectedEvidence(BaseModel):
    articles: List[int] = Field(default_factory=list)
    documents: List[str] = Field(default_factory=list)
    clauses: List[str] = Field(default_factory=list)
    legal_facts: List[str] = Field(default_factory=list)
    case_facts: List[str] = Field(default_factory=list)
    must_not_contain: List[str] = Field(default_factory=list)
    # For yes/no questions: the stance the article supports. Checked against the
    # generated answer so a correct citation with a reversed conclusion fails.
    answer_polarity: Optional[Literal["YES", "NO"]] = None


class GoldenQuestion(BaseModel):
    id: str = Field(pattern=r"^(?:L|C|H)\d{2}$")
    track: Track
    case_key: Optional[str] = Field(default=None, pattern=r"^case_\d{3}$")
    # Set when a question targets a statute other than the golden set default.
    legal_source_id: Optional[str] = Field(default=None, min_length=1)
    question: str = Field(min_length=1)
    expected: ExpectedEvidence = Field(default_factory=ExpectedEvidence)
    abstention: Optional[AbstentionCode] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_track_shape(self) -> "GoldenQuestion":
        expected = self.expected

        if self.abstention is not None:
            if expected.articles or expected.documents:
                raise ValueError(
                    f"{self.id}: an abstention question must not declare "
                    "expected articles or documents"
                )
            if expected.legal_facts or expected.case_facts:
                raise ValueError(
                    f"{self.id}: an abstention question must not declare facts"
                )
            if self.track != "LEGAL" and self.case_key is None:
                raise ValueError(f"{self.id}: CASE/HYBRID needs a case_key")
            return self

        if self.track == "LEGAL":
            if self.case_key is not None:
                raise ValueError(f"{self.id}: LEGAL must not carry a case_key")
            if expected.documents or expected.clauses or expected.case_facts:
                raise ValueError(f"{self.id}: LEGAL must not carry case evidence")
            if not expected.articles:
                raise ValueError(f"{self.id}: LEGAL needs expected articles")
        elif self.track == "CASE":
            if self.case_key is None:
                raise ValueError(f"{self.id}: CASE needs a case_key")
            if expected.articles or expected.legal_facts:
                raise ValueError(f"{self.id}: CASE must not carry legal evidence")
            if not expected.documents:
                raise ValueError(f"{self.id}: CASE needs expected documents")
        else:  # HYBRID
            if self.case_key is None:
                raise ValueError(f"{self.id}: HYBRID needs a case_key")
            if not expected.articles or not expected.documents:
                raise ValueError(
                    f"{self.id}: HYBRID needs both legal articles and case documents"
                )
        return self


class GoldenSet(BaseModel):
    version: str = Field(min_length=1)
    legal_source_id: str = Field(min_length=1)
    corpus_version: str = Field(min_length=1)
    fixtures: List[str] = Field(default_factory=list)
    questions: List[GoldenQuestion] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_questions(self) -> "GoldenSet":
        ids = [question.id for question in self.questions]
        if len(ids) != len(set(ids)):
            raise ValueError("golden-set question ids must be unique")
        for question in self.questions:
            if question.case_key and question.case_key not in self.fixtures:
                raise ValueError(
                    f"{question.id}: case {question.case_key} is not in fixtures"
                )
        return self

    def source_for(self, question: GoldenQuestion) -> str:
        """Statute a question is graded against."""
        return question.legal_source_id or self.legal_source_id

    @property
    def legal_source_ids(self) -> List[str]:
        """Every statute referenced by the set, in first-seen order."""
        seen: List[str] = []
        for question in self.questions:
            source = self.source_for(question)
            if source not in seen:
                seen.append(source)
        return seen


def load_golden_set(path: str | Path) -> GoldenSet:
    return GoldenSet.model_validate_json(Path(path).read_text(encoding="utf-8"))
