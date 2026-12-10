"""Audit trail tests. The table is append-only, so a test run leaves a few small rows
under random organization ids in the development database; nothing deletes them."""
import base64
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from test_ingest_case import HashEmbedder, cleanup, conn, make_input  # noqa: E402,F401
from test_pipeline import INFOS, make_request  # noqa: E402

from app.answer.pipeline import Services  # noqa: E402
from app.api.main import app, get_services  # noqa: E402
from app.audit.log import safe_metadata  # noqa: E402
from app.llm.chat import FakeChat  # noqa: E402

KEY = Ed25519PrivateKey.generate()


def rows(conn, org, action=None, correlation_id=None):
    q = "SELECT action, outcome, case_id, metadata FROM audit_events WHERE organization_id=%s"
    params = [org]
    if action:
        q += " AND action=%s"
        params.append(action)
    if correlation_id:  # fixtures reuse one organization, so isolate by request
        q += " AND correlation_id=%s"
        params.append(correlation_id)
    return conn.execute(q + " ORDER BY occurred_at", params).fetchall()


@pytest.fixture(scope="module")
def real_embedder():
    from app.embed.ollama import from_env
    try:
        e = from_env()
        e.embed_query("اختبار")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Ollama not available: {exc}")
    return e


@pytest.fixture
def client(conn, monkeypatch, real_embedder):
    monkeypatch.delenv("SANAD_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("SANAD_AUTH_PUBLIC_KEY", raising=False)
    app.dependency_overrides[get_services] = lambda: Services(
        conn, real_embedder, FakeChat(), INFOS, {}, legal_approved_only=False)
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def test_safe_metadata_drops_text_secrets_and_nested_values():
    meta = safe_metadata({"reason": "X", "question": "ما حكم ...", "token": "t", "n": 3, "ok": True,
                          "nested": {"a": 1}, "list": [1], "long": "x" * 500, "doc": uuid4()})
    assert set(meta) == {"reason", "n", "ok", "long", "doc"} and len(meta["long"]) == 200


def test_audit_table_is_append_only(conn):
    org = uuid4()
    conn.execute("INSERT INTO audit_events (id, actor_id, organization_id, action, outcome, occurred_at) "
                 "VALUES (%s,%s,%s,'LOGIN','SUCCESS',now())", (uuid4(), uuid4(), org))
    conn.commit()
    for sql in ("UPDATE audit_events SET outcome='DENIED' WHERE organization_id=%s",
                "DELETE FROM audit_events WHERE organization_id=%s"):
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute(sql, (org,))
        conn.rollback()
    assert len(rows(conn, org)) == 1


def test_invalid_signature_is_denied_and_audited(conn, client, monkeypatch):
    pub = KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    monkeypatch.setenv("SANAD_AUTH_PUBLIC_KEY", base64.b64encode(pub).decode())
    inp = make_input()  # signature "sig" is not a real signature
    r = client.post("/v1/ingest/case", json=inp.model_dump(mode="json"))
    assert r.status_code == 401
    (action, outcome, case_id, meta), = rows(conn, inp.organization_id)
    assert (action, outcome) == ("ACCESS_DENIED", "DENIED") and case_id == inp.case_id
    assert meta["reason"] == "AUTH_SIGNATURE_INVALID" and meta["actor_verified"] is False
    assert meta["path"] == "/v1/ingest/case"


def test_cross_case_question_is_denied_and_audited_without_the_question(conn, client):
    req = make_request("ما تاريخ استحقاق المبلغ المتبقي؟", authorized=False)
    r = client.post("/v1/assistant/query", json=req.model_dump(mode="json"))
    assert r.status_code == 200 and r.json()["abstention_code"] == "CROSS_CASE_REQUEST"
    (action, outcome, _, meta), = rows(conn, req.organization_id, correlation_id=req.correlation_id)
    assert (action, outcome) == ("ACCESS_DENIED", "DENIED") and meta["reason"] == "CROSS_CASE_REQUEST"
    assert "تاريخ" not in json.dumps(meta, ensure_ascii=False)


def test_chat_query_is_audited_with_metadata_only(conn, client):
    req = make_request("ما تعريف عقد البيع في القانون المدني؟", case_key=None)
    r = client.post("/v1/assistant/query", json=req.model_dump(mode="json"))
    assert r.status_code == 200
    (action, outcome, _, meta), = rows(conn, req.organization_id, correlation_id=req.correlation_id)
    assert action == "CHAT_QUERY" and outcome == "SUCCESS"
    assert set(meta) == {"mode", "status", "route"}
    assert "عقد" not in json.dumps(meta, ensure_ascii=False)


def test_delete_is_audited(conn, client):
    inp = make_input()
    try:
        client.post("/v1/ingest/case", json=inp.model_dump(mode="json"))
        body = {"organization_id": str(inp.organization_id), "case_id": str(inp.case_id),
                "document_id": str(inp.chunks[0].document_id),
                "auth_context": inp.auth_context.model_dump(mode="json")}
        assert client.post("/v1/ingest/case/delete-document", json=body).json()["deleted_chunks"] == 2
        (action, outcome, _, meta), = rows(conn, inp.organization_id, "RETENTION_DELETE")
        assert outcome == "SUCCESS" and meta["deleted_chunks"] == 2
    finally:
        cleanup(conn, inp)


def test_cross_tenant_ingest_is_audited(conn, client):
    victim, attacker = make_input(), make_input()
    attacker.chunks[0].id = victim.chunks[0].id
    try:
        assert client.post("/v1/ingest/case", json=victim.model_dump(mode="json")).status_code == 200
        r = client.post("/v1/ingest/case", json=attacker.model_dump(mode="json"))
        assert r.status_code == 403
        (action, outcome, _, meta), = rows(conn, attacker.organization_id)
        assert action == "ACCESS_DENIED" and meta["reason"] == "CROSS_TENANT_ACCESS_DENIED"
    finally:
        cleanup(conn, victim)
        cleanup(conn, attacker)


def test_expired_context_rejected_during_parsing_is_audited(conn, client):
    inp = make_input()
    body = inp.model_dump(mode="json")
    body["auth_context"]["issued_at"] = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    body["auth_context"]["expires_at"] = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    r = client.post("/v1/ingest/case", json=body)
    assert r.status_code == 401 and r.json()["error"]["code"] == "AUTH_CONTEXT_EXPIRED"
    (action, outcome, _, meta), = rows(conn, inp.organization_id)
    assert (action, outcome) == ("ACCESS_DENIED", "DENIED") and meta["reason"] == "AUTH_CONTEXT_EXPIRED"


def test_audit_failure_never_breaks_the_request(conn, client, monkeypatch):
    import app.audit.log as audit_log
    monkeypatch.setattr(audit_log, "write_event", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    req = make_request("ما تعريف عقد البيع في القانون المدني؟", case_key=None)
    assert client.post("/v1/assistant/query", json=req.model_dump(mode="json")).status_code == 200
