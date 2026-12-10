"""Shared primitives for every SANAD AI contract."""

from datetime import datetime, timezone
from typing import Any, Dict, Generic, Optional, TypeVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class BaseSchema(BaseModel):
    """Strict base model: unknown fields are rejected on purpose.

    Rejecting extra fields catches integration drift early. If a team needs a
    vendor-specific extension, add it to the contract explicitly.
    """

    model_config = ConfigDict(
        extra="forbid",
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class IDMixin(BaseSchema):
    id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TimestampMixin(BaseSchema):
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CorrelationMixin(BaseSchema):
    correlation_id: UUID = Field(default_factory=uuid4)


class ContractSchema(CorrelationMixin):
    """Base for every cross-boundary payload.

    `contract_version` is mandatory so the receiver can reject an incompatible
    payload instead of silently mis-reading it.
    """

    contract_version: str = Field(default="1.0", min_length=1)


class ErrorDetail(BaseSchema):
    code: str
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)
    retryable: bool = False


class JobErrorDetail(BaseSchema):
    code: str
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)
    retryable: bool = True
    retry_after_seconds: Optional[int] = Field(default=None, ge=0)


class Pagination(BaseSchema):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class Page(BaseSchema, Generic[T]):
    items: list[T] = Field(default_factory=list)
    total: int = Field(default=0, ge=0)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
