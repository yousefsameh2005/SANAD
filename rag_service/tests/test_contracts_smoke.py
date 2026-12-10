"""Step 1 smoke tests.

We are not testing RAG yet. We are testing that the shared contracts import
correctly and that the two security invariants we cannot afford to lose still
hold:

1. `case_id` alone is NOT authorization.
2. A case-scoped `AuthContext` requires server-side membership verification.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.shared.enums.statuses import AssistantMode
from app.shared.schemas.assistant import AssistantRequest
from app.shared.schemas.auth import AuthContext, RetrievalAuthFilter


def make_auth_context(**overrides):
    """Build a valid, unexpired AuthContext for tests."""
    organization_id = uuid4()
    user_id = uuid4()
    data = {
        "organization_id": organization_id,
        "user_id": user_id,
        "issued_at": datetime.now(timezone.utc),
        "expires_at": datetime.now(timezone.utc) + timedelta(hours=1),
        "signature": "test-signature",
    }
    data.update(overrides)
    return AuthContext(**data), organization_id, user_id


def test_case_id_alone_is_not_authorization():
    auth_filter = RetrievalAuthFilter(
        organization_id=uuid4(),
        case_id=uuid4(),
    )

    assert auth_filter.is_empty() is True
    with pytest.raises(ValueError, match="case_id alone is not authorization"):
        auth_filter.validate_not_empty()


def test_authorized_version_makes_the_filter_valid():
    auth_filter = RetrievalAuthFilter(
        organization_id=uuid4(),
        case_id=uuid4(),
        authorized_version_ids=[uuid4()],
    )

    assert auth_filter.is_empty() is False


def test_case_scoped_auth_context_requires_membership_verification():
    with pytest.raises(ValidationError, match="case_membership_verified"):
        make_auth_context(
            case_id=uuid4(),
            case_membership_verified=False,
        )


def test_case_mode_requires_case_id():
    auth_context, organization_id, user_id = make_auth_context()

    with pytest.raises(ValidationError, match="CASE/HYBRID mode requires case_id"):
        AssistantRequest(
            organization_id=organization_id,
            user_id=user_id,
            question="ما مدة الإيجار؟",
            mode=AssistantMode.CASE,
            auth_context=auth_context,
        )


def test_contract_version_and_correlation_id_are_present():
    auth_context, organization_id, user_id = make_auth_context()

    request = AssistantRequest(
        organization_id=organization_id,
        user_id=user_id,
        question="ما مدة التقادم؟",
        mode=AssistantMode.LEGAL,
        auth_context=auth_context,
    )

    assert request.contract_version == "1.0"
    assert request.correlation_id is not None
