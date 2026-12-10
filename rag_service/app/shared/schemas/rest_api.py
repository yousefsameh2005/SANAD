"""Backend <-> Frontend REST contracts (unified schema section 18).

Normative payloads so the frontend can build against mocks and the backend can
validate. They never enter the AI transport. Nothing here carries
``password_hash`` or another tenant's ids.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any, Dict, Generic, List, Literal, Optional, TypeVar
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator, model_validator

from app.shared.enums.statuses import (
    CaseRole,
    CaseStatus,
    DeadlineVerificationStatus,
    DocumentLifecycleStatus,
    ErrorCode,
    ExportFormat,
    FileFormat,
    FirmRole,
    JobStatus,
    LegalDocumentType,
    MembershipStatus,
    NotificationType,
    OrganizationStatus,
    RetentionAction,
    AssistantMode,
)
from app.shared.schemas.common import BaseSchema, ContractSchema, ErrorDetail
from app.shared.schemas.identity import (
    OrganizationMember,
    User,
    _EMAIL_RE,
    _PHONE_RE,
    _SYNDICATE_RE,
)

T = TypeVar("T")

# ---------------------------------------------------------------------------
# 18.0 Common envelope
# ---------------------------------------------------------------------------
ApiError = ErrorDetail  # code, message, details, retryable


class PageMeta(BaseSchema):
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_items: int = Field(ge=0)
    total_pages: int = Field(ge=0)

    @classmethod
    def of(cls, page: int, page_size: int, total_items: int) -> "PageMeta":
        return cls(page=page, page_size=page_size, total_items=total_items,
                   total_pages=math.ceil(total_items / page_size) if total_items else 0)


class Paginated(BaseSchema, Generic[T]):
    """Every list endpoint returns ``items`` + ``meta``."""

    items: List[T] = Field(default_factory=list)
    meta: PageMeta


# ---------------------------------------------------------------------------
# 18.1 Authentication
# ---------------------------------------------------------------------------
_UPPER, _DIGIT, _SPECIAL = re.compile(r"[A-Z]"), re.compile(r"\d"), re.compile(r"[^A-Za-z0-9\s]")


def validate_password_policy(value: str) -> str:
    """At least 8 characters with 1 uppercase letter, 1 digit and 1 special character."""
    if len(value) < 8:
        raise ValueError("password must be at least 8 characters")
    if not _UPPER.search(value):
        raise ValueError("password must contain an uppercase letter")
    if not _DIGIT.search(value):
        raise ValueError("password must contain a digit")
    if not _SPECIAL.search(value):
        raise ValueError("password must contain a special character")
    return value


class SecretSchema(ContractSchema):
    """Passwords and tokens must not be trimmed or echoed."""

    model_config = ConfigDict(str_strip_whitespace=False, hide_input_in_errors=True)


class RegisterRequest(SecretSchema):
    full_name: str = Field(min_length=1, max_length=200)
    email: str
    phone: str
    password: str
    syndicate_id: Optional[str] = None

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip()
        if not _EMAIL_RE.match(v):
            raise ValueError("invalid email format")
        return v.lower()

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = v.strip()
        if not _PHONE_RE.match(v):
            raise ValueError("phone must be 11 digits starting with 010/011/012/015")
        return v

    @field_validator("syndicate_id")
    @classmethod
    def _syndicate(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _SYNDICATE_RE.match(v):
            raise ValueError("syndicate_id must be 6-8 digits")
        return v

    _password = field_validator("password")(lambda cls, v: validate_password_policy(v))


class LoginRequest(SecretSchema):
    email: str
    password: str = Field(min_length=1)


class TokenResponse(ContractSchema):
    access_token: str = Field(min_length=1)
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int = Field(default=86400, gt=0)  # JWT lives 24h
    user: User
    memberships: List[OrganizationMember] = Field(default_factory=list)


class PasswordResetRequest(ContractSchema):
    """The endpoint always answers 202, whether or not the email exists."""

    email: str

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if not _EMAIL_RE.match(v):
            raise ValueError("invalid email format")
        return v.lower()


class PasswordResetConfirm(SecretSchema):
    """Token: 15 minutes, single use, hashed at rest."""

    token: str = Field(min_length=1)
    new_password: str

    _password = field_validator("new_password")(lambda cls, v: validate_password_policy(v))


class LoginFailure(ContractSchema):
    """Five failures lock the account for 15 minutes (``ACCOUNT_LOCKED``)."""

    attempts_remaining: int = Field(ge=0, le=5)
    locked_until: Optional[datetime] = None

    @model_validator(mode="after")
    def locked_when_no_attempts(self) -> "LoginFailure":
        if self.attempts_remaining == 0 and self.locked_until is None:
            raise ValueError("locked_until is required when no attempts remain")
        return self


class SessionRevoked(ContractSchema):
    reason: str = Field(min_length=1)
    revoked_at: datetime


# ---------------------------------------------------------------------------
# 18.2 Organization and membership
# ---------------------------------------------------------------------------
class OrganizationCreateRequest(ContractSchema):
    name: str = Field(min_length=1, max_length=200)


class InviteMemberRequest(ContractSchema):
    email: str
    firm_role: FirmRole
    expires_in_hours: int = Field(default=72, ge=1, le=24 * 30)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if not _EMAIL_RE.match(v):
            raise ValueError("invalid email format")
        return v.lower()


class AcceptInvitationRequest(SecretSchema):
    token: str = Field(min_length=1)


class UpdateMemberRoleRequest(ContractSchema):
    firm_role: FirmRole


class MemberSummary(ContractSchema):
    member_id: UUID
    user: User
    firm_role: FirmRole
    status: MembershipStatus
    joined_at: datetime


class OrganizationSettings(ContractSchema):
    name: str = Field(min_length=1, max_length=200)
    status: OrganizationStatus


# ---------------------------------------------------------------------------
# 18.6 (defined early: CaseSummary uses it) deadlines summary
# ---------------------------------------------------------------------------
class DeadlineSummary(ContractSchema):
    case_id: UUID
    deadline_date: date
    verification_status: DeadlineVerificationStatus
    days_remaining: int  # negative when overdue
    rule_id: str = Field(min_length=1)
    rule_version: str = Field(min_length=1)


# ---------------------------------------------------------------------------
# 18.3 Case management
# ---------------------------------------------------------------------------
class CaseCreateRequest(ContractSchema):
    """The organization comes from auth, never from the body."""

    title: str = Field(min_length=1, max_length=300)
    court_ref_number: str = Field(min_length=1, max_length=100)


class CaseUpdateRequest(ContractSchema):
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    court_ref_number: Optional[str] = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def something_to_update(self) -> "CaseUpdateRequest":
        if self.title is None and self.court_ref_number is None:
            raise ValueError("at least one field must be provided")
        return self


class CaseArchiveRequest(ContractSchema):
    """Soft archive only."""

    reason: Optional[str] = None


class CaseAssignmentRequest(ContractSchema):
    member_id: UUID
    case_role: CaseRole


class CaseSummary(ContractSchema):
    case_id: UUID
    title: str = Field(min_length=1)
    court_ref_number: str = Field(min_length=1)
    status: CaseStatus
    document_count: int = Field(ge=0)
    open_finding_count: int = Field(ge=0)
    next_deadline: Optional[DeadlineSummary] = None


class CaseMemberSummary(ContractSchema):
    member_id: UUID
    user: User
    case_role: CaseRole
    status: MembershipStatus


# ---------------------------------------------------------------------------
# 18.4 Document upload (the multipart request itself is not JSON)
# ---------------------------------------------------------------------------
class DocumentUploadResponse(ContractSchema):
    document_id: UUID
    version_id: UUID
    job_id: UUID
    lifecycle_status: DocumentLifecycleStatus = DocumentLifecycleStatus.RECEIVED
    detected_format: FileFormat
    checksum_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")

    @field_validator("lifecycle_status")
    @classmethod
    def received(cls, v: DocumentLifecycleStatus) -> DocumentLifecycleStatus:
        if v != DocumentLifecycleStatus.RECEIVED:
            raise ValueError("a new upload starts as RECEIVED")
        return v


# ---------------------------------------------------------------------------
# 18.5 Profile, saved items, searches
# ---------------------------------------------------------------------------
class ProfileUpdateRequest(ContractSchema):
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    phone: Optional[str] = None
    law_firm_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    syndicate_id: Optional[str] = None

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _PHONE_RE.match(v):
            raise ValueError("phone must be 11 digits starting with 010/011/012/015")
        return v

    @field_validator("syndicate_id")
    @classmethod
    def _syndicate(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _SYNDICATE_RE.match(v):
            raise ValueError("syndicate_id must be 6-8 digits")
        return v


class SavedItem(ContractSchema):
    item_type: Literal["CASE", "LEGAL_ARTICLE", "SEARCH_QUERY"]
    ref_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    saved_at: datetime
    # Section 18.5: a saved case the user can no longer open is returned as
    # ACCESS_REVOKED, not with its content.
    access_status: Literal["AVAILABLE", "ACCESS_REVOKED"] = "AVAILABLE"


class SavedSearch(ContractSchema):
    query: str = Field(min_length=1)
    mode: AssistantMode
    created_at: datetime


class SavedItemsResponse(ContractSchema):
    active_cases: List[SavedItem] = Field(default_factory=list)
    archived_cases: List[SavedItem] = Field(default_factory=list)
    saved_articles: List[SavedItem] = Field(default_factory=list)
    recent_searches: List[SavedSearch] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 18.6 Dashboard
# ---------------------------------------------------------------------------
class DashboardSummary(ContractSchema):
    """Counts are computed after permission filtering; no text or PII appears."""

    active_cases: int = Field(ge=0)
    archived_cases: int = Field(ge=0)
    documents_by_type: Dict[LegalDocumentType, int] = Field(default_factory=dict)
    total_findings: int = Field(ge=0)
    open_findings: int = Field(ge=0)
    inconsistency_rate: float = Field(ge=0.0, le=1.0)
    upcoming_deadlines: List[DeadlineSummary] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent_counts(self) -> "DashboardSummary":
        if self.open_findings > self.total_findings:
            raise ValueError("open_findings cannot exceed total_findings")
        if any(count < 0 for count in self.documents_by_type.values()):
            raise ValueError("document counts cannot be negative")
        return self


# ---------------------------------------------------------------------------
# 18.7 Export, retention, deletion
# ---------------------------------------------------------------------------
class ExportRequest(ContractSchema):
    format: ExportFormat
    scope: Literal["CASE", "DOCUMENT", "FINDINGS"]
    case_id: Optional[UUID] = None
    document_ids: Optional[List[UUID]] = None

    @model_validator(mode="after")
    def scope_needs_target(self) -> "ExportRequest":
        if self.scope in ("CASE", "FINDINGS") and self.case_id is None:
            raise ValueError(f"{self.scope} export requires case_id")
        if self.scope == "DOCUMENT" and not self.document_ids:
            raise ValueError("DOCUMENT export requires document_ids")
        return self


class ExportResponse(ContractSchema):
    export_id: UUID
    status: JobStatus
    file_reference: Optional[str] = None
    expires_at: Optional[datetime] = None


class RetentionPolicy(ContractSchema):
    """No default period is invented: without an approved policy hard delete is blocked."""

    organization_id: UUID
    retention_days: Optional[int] = Field(default=None, gt=0)
    legal_hold: bool = False
    approved_by: UUID
    approved_at: datetime


class DeletionRequest(ContractSchema):
    action: RetentionAction
    target_type: Literal["CASE", "DOCUMENT"]
    target_id: UUID
    reason: str = Field(min_length=1)


_BLOCKING = (ErrorCode.RETENTION_POLICY_REQUIRED, ErrorCode.LEGAL_HOLD_ACTIVE)


class DeletionResponse(ContractSchema):
    action: RetentionAction
    affected_documents: int = Field(ge=0)
    affected_chunks: int = Field(ge=0)
    affected_embeddings: int = Field(ge=0)
    affected_exports: int = Field(ge=0)
    blocked_reason: Optional[ErrorCode] = None

    @model_validator(mode="after")
    def blocked_means_nothing_deleted(self) -> "DeletionResponse":
        if self.blocked_reason is not None:
            if self.blocked_reason not in _BLOCKING:
                raise ValueError("blocked_reason must be RETENTION_POLICY_REQUIRED or LEGAL_HOLD_ACTIVE")
            if any((self.affected_documents, self.affected_chunks, self.affected_embeddings, self.affected_exports)):
                raise ValueError("a blocked deletion must not report affected items")
        return self


def check_deletion_allowed(action: RetentionAction, policy: Optional[RetentionPolicy]) -> Optional[ErrorCode]:
    """``None`` when the action may proceed, else the blocking code.

    ARCHIVE and SOFT_DELETE are reversible. HARD_DELETE needs an approved policy
    and no legal hold; a legal hold performs no deletion.
    """
    if action != RetentionAction.HARD_DELETE:
        return None
    if policy is None:
        return ErrorCode.RETENTION_POLICY_REQUIRED
    if policy.legal_hold:
        return ErrorCode.LEGAL_HOLD_ACTIVE
    return None


# ---------------------------------------------------------------------------
# 18.8 Notifications
# ---------------------------------------------------------------------------
_ID_OR_DATE = re.compile(
    r"^(?:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    r"|\d{4}-\d{2}-\d{2}(?:[T ][0-9:.]+(?:Z|[+-]\d{2}:?\d{2})?)?)$"
)


class Notification(ContractSchema):
    notification_id: UUID
    type: NotificationType
    case_id: Optional[UUID] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    read_at: Optional[datetime] = None

    @field_validator("payload")
    @classmethod
    def ids_and_dates_only(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        for key, item in value.items():
            if item is None or isinstance(item, (bool, int, float)):
                continue
            if isinstance(item, str) and _ID_OR_DATE.match(item):
                continue
            raise ValueError(f"payload[{key!r}] must be an id, a date or a number (no free text, no PII)")
        return value


class NotificationPreference(ContractSchema):
    type: NotificationType
    channel: str = Field(min_length=1)
    enabled: bool


def notification_type_for_deadline(status: DeadlineVerificationStatus) -> NotificationType:
    """``DEADLINE_DUE`` only for lawyer-verified deadlines; others ask for review."""
    if status == DeadlineVerificationStatus.LAWYER_VERIFIED:
        return NotificationType.DEADLINE_DUE
    return NotificationType.REVIEW_REQUIRED
