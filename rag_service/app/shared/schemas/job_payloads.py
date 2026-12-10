"""Typed job payloads and results (unified schema section 19, F-09).

``JobCreate.payload`` in ``jobs.py`` is a plain dict and is left unchanged.
``TypedJobCreate`` is the same contract plus the section 19 rule: the payload
must be a valid instance of the model registered for ``job_type``. The wire
format is identical, so a backend can adopt it without changing any payload.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple, Type
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import JobType
from app.shared.schemas.approval import FactUpdateRequest, FactUpdateResult
from app.shared.schemas.common import BaseSchema, ContractSchema
from app.shared.schemas.deadlines import DeadlineExtractionRequest, DeadlineExtractionResponse
from app.shared.schemas.jobs import JobCreate
from app.shared.schemas.member1 import Member1Output
from app.shared.schemas.member2 import Member2Input, Member2Output
from app.shared.schemas.member3 import Member3Input, Member3Output
from app.shared.schemas.member4 import (
    CaseRAGIngestInput,
    CaseRAGIngestOutput,
    LegalRAGIngestInput,
    LegalRAGIngestOutput,
)
from app.shared.schemas.redaction import RedactionRequest, RedactionResponse

# Section 19 names the deadline job models Input/Output; the existing contract
# calls them Request/Response. They are the same classes.
DeadlineExtractionInput = DeadlineExtractionRequest
DeadlineExtractionOutput = DeadlineExtractionResponse


class DocumentProcessingPayload(ContractSchema):
    document_id: UUID
    version_id: UUID
    file_reference: str = Field(min_length=1)
    processing_run_id: UUID


class ReindexRequest(ContractSchema):
    document_ids: List[UUID] = Field(default_factory=list)
    version_ids: List[UUID] = Field(default_factory=list)
    reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def has_target(self) -> "ReindexRequest":
        if not self.document_ids and not self.version_ids:
            raise ValueError("document_ids or version_ids is required")
        return self


class ReindexResult(ContractSchema):
    """Counts; the document does not say whether these are lists or numbers."""

    indexed: int = Field(ge=0)
    skipped: int = Field(ge=0)
    failed: int = Field(ge=0)


JOB_MODELS: Dict[JobType, Tuple[Type[BaseSchema], Type[BaseSchema]]] = {
    JobType.DOCUMENT_PROCESSING: (DocumentProcessingPayload, Member1Output),
    JobType.LEGAL_EXTRACTION: (Member2Input, Member2Output),
    JobType.CONSISTENCY_ANALYSIS: (Member3Input, Member3Output),
    JobType.LEGAL_RAG_INGESTION: (LegalRAGIngestInput, LegalRAGIngestOutput),
    JobType.CASE_RAG_INGESTION: (CaseRAGIngestInput, CaseRAGIngestOutput),
    JobType.FACT_UPDATE: (FactUpdateRequest, FactUpdateResult),
    JobType.REDACTION: (RedactionRequest, RedactionResponse),
    JobType.DEADLINE_EXTRACTION: (DeadlineExtractionRequest, DeadlineExtractionResponse),
    JobType.REINDEX: (ReindexRequest, ReindexResult),
}


def validate_job_payload(job_type: JobType, payload: Dict[str, Any]) -> BaseSchema:
    return JOB_MODELS[job_type][0].model_validate(payload)


def validate_job_result(job_type: JobType, result: Dict[str, Any]) -> BaseSchema:
    return JOB_MODELS[job_type][1].model_validate(result)


class TypedJobCreate(JobCreate):
    @model_validator(mode="after")
    def payload_matches_job_type(self) -> "TypedJobCreate":
        validate_job_payload(self.job_type, self.payload)
        return self
