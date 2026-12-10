"""Job contracts for Celery/Redis-backed work.

Every job carries a correlation ID, a job type, an idempotency key and a
bounded retry policy. Job state is persisted so a worker restart cannot lose
track of a document.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import UUID

from pydantic import Field

from app.shared.enums.statuses import JobStatus, JobType, ProcessingStatus
from app.shared.schemas.auth import RetrievalAuthFilter
from app.shared.schemas.common import (
    ContractSchema,
    IDMixin,
    JobErrorDetail,
)


class JobCreate(ContractSchema):
    job_type: JobType
    organization_id: UUID
    case_id: Optional[UUID] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=0, ge=0, le=10)
    idempotency_key: Optional[str] = Field(default=None, min_length=1, max_length=200)
    auth_context: Optional[RetrievalAuthFilter] = None
    timeout_seconds: int = Field(default=300, gt=0)
    max_retries: int = Field(default=3, ge=0, le=10)


class JobBase(ContractSchema):
    job_type: JobType
    organization_id: UUID
    case_id: Optional[UUID] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    status: JobStatus = JobStatus.QUEUED
    priority: int = Field(default=0, ge=0, le=10)
    result: Optional[Dict[str, Any]] = None
    error: Optional[JobErrorDetail] = None
    retry_count: int = Field(default=0, ge=0)
    max_retries: int = Field(default=3, ge=0, le=10)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    progress: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    current_step: Optional[str] = None
    timeout_seconds: int = Field(default=300, gt=0)
    auth_context: Optional[RetrievalAuthFilter] = None
    idempotency_key: Optional[str] = None


class Job(JobBase, IDMixin):
    pass


class JobStatusResponse(ContractSchema):
    job_id: UUID
    job_type: JobType
    status: JobStatus
    progress: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    current_step: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    error: Optional[JobErrorDetail] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    retry_count: int = Field(default=0, ge=0)
    max_retries: int = Field(default=3, ge=0, le=10)


class JobStepProgress(ContractSchema):
    step_name: str = Field(min_length=1)
    status: ProcessingStatus
    progress: float = Field(ge=0.0, le=1.0)
    message: Optional[str] = None
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
