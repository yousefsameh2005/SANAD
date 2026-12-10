"""Organization, user, membership and case tenancy models.

The SRS v2.1 moved ownership from individual users to organizations. These
models encode that: a Case belongs to an Organization, and access is granted
through OrganizationMembers + CaseMembers. A client-provided role is never
trusted; the backend resolves it server-side.
"""

import re
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.shared.enums.statuses import (
    CaseRole,
    CaseStatus,
    FirmRole,
    InvitationStatus,
    MembershipStatus,
    OrganizationStatus,
    PlatformRole,
)
from app.shared.schemas.common import IDMixin

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^01[0125]\d{8}$")
_SYNDICATE_RE = re.compile(r"^\d{6,8}$")


class Organization(IDMixin):
    name: str = Field(min_length=1, max_length=200)
    status: OrganizationStatus = OrganizationStatus.ACTIVE
    created_by: UUID


class User(IDMixin):
    full_name: str = Field(min_length=1, max_length=200)
    email: str
    phone: str
    syndicate_id: Optional[str] = None
    platform_role: PlatformRole = PlatformRole.USER

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        if not _EMAIL_RE.match(value):
            raise ValueError("invalid email format")
        return value.lower()

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        if not _PHONE_RE.match(value):
            raise ValueError("phone must be 11 digits starting with 010/011/012/015")
        return value

    @field_validator("syndicate_id")
    @classmethod
    def validate_syndicate_id(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not _SYNDICATE_RE.match(value):
            raise ValueError("syndicate_id must be 6-8 digits")
        return value


class OrganizationMember(IDMixin):
    organization_id: UUID
    user_id: UUID
    firm_role: FirmRole
    status: MembershipStatus = MembershipStatus.ACTIVE
    joined_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class OrganizationInvitation(IDMixin):
    organization_id: UUID
    email: str
    role: FirmRole
    token_hash: str = Field(min_length=1)
    status: InvitationStatus = InvitationStatus.PENDING
    expires_at: datetime
    accepted_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        if not _EMAIL_RE.match(value):
            raise ValueError("invalid email format")
        return value.lower()

    @model_validator(mode="after")
    def validate_invitation(self) -> "OrganizationInvitation":
        if self.expires_at <= datetime.now(timezone.utc):
            raise ValueError("invitation has expired")
        if self.status == InvitationStatus.ACCEPTED and self.accepted_at is None:
            raise ValueError("accepted invitation requires accepted_at")
        return self


class Case(IDMixin):
    organization_id: UUID
    created_by: UUID
    title: str = Field(min_length=1, max_length=300)
    court_ref_number: str = Field(min_length=1, max_length=120)
    status: CaseStatus = CaseStatus.ACTIVE


class CaseMember(IDMixin):
    case_id: UUID
    member_id: UUID
    case_role: CaseRole
    status: MembershipStatus = MembershipStatus.ACTIVE
    assigned_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
