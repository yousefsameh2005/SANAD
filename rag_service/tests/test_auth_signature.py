import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from test_ingest_case import HashEmbedder, cleanup, conn, make_input  # noqa: E402,F401

from app.answer.pipeline import Services  # noqa: E402
from app.api.main import app, get_services  # noqa: E402
from app.llm.chat import FakeChat  # noqa: E402
from app.security.auth_signature import (  # noqa: E402
    SignatureError, canonical_payload, sign_auth_context, verify_auth_context)
from app.shared.schemas.auth import AuthContext, AuthorizedDocumentVersion  # noqa: E402

KEY = Ed25519PrivateKey.generate()
PUB = KEY.public_key()


def ctx(**kw):
    now = datetime.now(timezone.utc)
    base = dict(organization_id=uuid4(), case_id=uuid4(), user_id=uuid4(), case_membership_verified=True,
                authorized_document_versions=[AuthorizedDocumentVersion(document_id=uuid4(), document_version_id=uuid4())],
                expires_at=now + timedelta(hours=1), signature="x")
    base.update(kw)
    c = AuthContext(**base)
    return c.model_copy(update={"signature": sign_auth_context(c, KEY)})


def test_valid_signature_passes_and_order_of_lists_does_not_matter():
    c = ctx(authorized_document_versions=[AuthorizedDocumentVersion(document_id=uuid4(), document_version_id=uuid4()),
                                          AuthorizedDocumentVersion(document_id=uuid4(), document_version_id=uuid4())])
    verify_auth_context(c, PUB)
    flipped = c.model_copy(update={"authorized_document_versions": list(reversed(c.authorized_document_versions))})
    verify_auth_context(flipped, PUB)


@pytest.mark.parametrize("field,value", [
    ("organization_id", uuid4()), ("user_id", uuid4()), ("case_membership_verified", False),
    ("issuer", "someone-else"),
    ("authorized_document_versions", [AuthorizedDocumentVersion(document_id=uuid4(), document_version_id=uuid4())]),
])
def test_tampering_any_signed_field_is_detected(field, value):
    c = ctx()
    with pytest.raises(SignatureError):
        verify_auth_context(c.model_copy(update={field: value}), PUB)


def test_extended_expiry_is_detected():
    c = ctx()
    with pytest.raises(SignatureError):
        verify_auth_context(c.model_copy(update={"expires_at": c.expires_at + timedelta(days=30)}), PUB)


def test_wrong_key_garbage_and_wrong_algorithm_are_rejected():
    c = ctx()
    other = Ed25519PrivateKey.generate().public_key()
    with pytest.raises(SignatureError):
        verify_auth_context(c, other)
    with pytest.raises(SignatureError):
        verify_auth_context(c.model_copy(update={"signature": "not base64 !!"}), PUB)
    with pytest.raises(SignatureError):
        verify_auth_context(c.model_copy(update={"signature_algorithm": "HS256"}), PUB)


def test_no_key_configured_means_unverified_dev_mode(monkeypatch):
    monkeypatch.delenv("SANAD_AUTH_PUBLIC_KEY", raising=False)
    verify_auth_context(ctx().model_copy(update={"signature": "anything"}))


def test_payload_is_stable_and_excludes_the_signature():
    c = ctx()
    assert canonical_payload(c) == canonical_payload(c.model_copy(update={"signature": "other"}))
    assert b"signature\"" not in canonical_payload(c).replace(b"signature_algorithm", b"")


def test_endpoints_reject_unsigned_context_when_a_key_is_configured(conn, monkeypatch):
    import base64
    from cryptography.hazmat.primitives import serialization
    raw = PUB.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    monkeypatch.setenv("SANAD_AUTH_PUBLIC_KEY", base64.b64encode(raw).decode())
    monkeypatch.delenv("SANAD_SERVICE_TOKEN", raising=False)
    app.dependency_overrides[get_services] = lambda: Services(
        conn, HashEmbedder(), FakeChat(), {}, {}, legal_approved_only=False)
    client = TestClient(app, raise_server_exceptions=False)
    inp = make_input()
    try:
        body = inp.model_dump(mode="json")  # signature "sig" is not a real signature
        r = client.post("/v1/ingest/case", json=body)
        assert r.status_code == 401 and r.json()["error"]["code"] == "AUTH_SIGNATURE_INVALID"
        assert conn.execute("SELECT count(*) FROM case_chunks WHERE case_id=%s", (inp.case_id,)).fetchone()[0] == 0
        signed = inp.auth_context.model_copy(update={"signature": sign_auth_context(inp.auth_context, KEY)})
        body["auth_context"] = signed.model_dump(mode="json")
        r = client.post("/v1/ingest/case", json=body)
        assert r.status_code == 200
        assert client.get("/v1/health").json().get("auth_signature") == "VERIFIED"
    finally:
        app.dependency_overrides.clear()
        cleanup(conn, inp)
