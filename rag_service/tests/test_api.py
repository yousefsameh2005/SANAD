import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from test_pipeline import HYBRID_Q, INFOS, by_system, make_request, manifest  # noqa: E402

from app.answer.pipeline import Services  # noqa: E402
from app.api.main import app, get_services  # noqa: E402
from app.embed.ollama import from_env  # noqa: E402
from app.llm.chat import FakeChat  # noqa: E402
from app.shared.enums.statuses import AssistantMode  # noqa: E402
from app.store.db import connect  # noqa: E402


@pytest.fixture(scope="module")
def conn_embedder():
    try:
        conn, embedder = connect(), from_env()
        embedder.embed_query("اختبار")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database or Ollama not available: {exc}")
    yield conn, embedder
    conn.close()


@pytest.fixture
def client(conn_embedder, monkeypatch):
    conn, embedder = conn_embedder
    monkeypatch.delenv("SANAD_SERVICE_TOKEN", raising=False)
    monkeypatch.setenv("ALLOW_PENDING_SOURCES", "1")
    chat = by_system()
    names = {UUID(d["document_id"]): d["filename"] for d in manifest("case_001")["documents"]}
    app.dependency_overrides[get_services] = lambda: Services(
        conn, embedder, chat, INFOS, names, legal_approved_only=False)
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def body(request):
    return request.model_dump(mode="json")


def test_health_reports_dependencies(client):
    r = client.get("/v1/health")
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "ok" and j["database"] and j["ollama"] and j["legal_chunks"] == 1404
    assert j["auth"] == "OPEN_DEV_ONLY"


def test_assistant_legal_question(client):
    r = client.post("/v1/assistant/query",
                    json=body(make_request("ما تعريف عقد البيع في القانون المدني؟", case_key=None)))
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "ANSWERED" and j["answer_parts"][0]["source_scope"] == "LEGAL"
    assert j["citations"]["legal_citations"]
    assert r.headers["X-Correlation-Id"]


def test_assistant_hybrid_returns_two_parts(client):
    r = client.post("/v1/assistant/query", json=body(make_request(HYBRID_Q, AssistantMode.HYBRID)))
    assert r.status_code == 200
    assert [p["source_scope"] for p in r.json()["answer_parts"]] == ["LEGAL", "CASE"]


def test_refusal_is_a_200_with_a_code_not_an_error(client):
    r = client.post("/v1/assistant/query",
                    json=body(make_request("ما عقوبة السرقة بظروف مشددة؟", case_key=None)))
    assert r.status_code == 200
    assert r.json()["status"] == "ABSTAINED" and r.json()["abstention_code"] == "NO_LEGAL_SOURCE"


def test_invalid_body_gets_the_error_envelope_without_echoing_input(client):
    r = client.post("/v1/assistant/query", json={"question": "سري جدا"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_ERROR" and err["retryable"] is False
    assert "سري جدا" not in r.text


def test_expired_auth_context_is_401(client):
    payload = body(make_request("ما تعريف البيع؟", case_key=None))
    payload["auth_context"]["issued_at"] = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    payload["auth_context"]["expires_at"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    r = client.post("/v1/assistant/query", json=payload)
    assert r.status_code == 401 and r.json()["error"]["code"] == "AUTH_CONTEXT_EXPIRED"


def test_case_without_verified_membership_is_403(client):
    payload = body(make_request("ما مضمون البند الخامس؟", AssistantMode.CASE))
    payload["auth_context"]["case_membership_verified"] = False
    r = client.post("/v1/assistant/query", json=payload)
    assert r.status_code == 403 and r.json()["error"]["code"] == "CASE_ACCESS_DENIED"


def test_service_token_is_enforced_when_configured(client, monkeypatch):
    monkeypatch.setenv("SANAD_SERVICE_TOKEN", "s3cret")
    payload = body(make_request("ما تعريف البيع؟", case_key=None))
    assert client.post("/v1/assistant/query", json=payload).status_code == 401
    bad = client.post("/v1/assistant/query", json=payload, headers={"X-Service-Token": "nope"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "UNAUTHORIZED_ACCESS"
    ok = client.post("/v1/assistant/query", json=payload, headers={"X-Service-Token": "s3cret"})
    assert ok.status_code == 200
    assert client.get("/v1/health").status_code == 200  # probes stay open


def test_database_failure_is_503_and_retryable(monkeypatch):
    def broken():
        raise psycopg.OperationalError("down")
        yield  # pragma: no cover

    monkeypatch.delenv("SANAD_SERVICE_TOKEN", raising=False)
    app.dependency_overrides[get_services] = broken
    try:
        r = TestClient(app, raise_server_exceptions=False).post(
            "/v1/assistant/query", json=body(make_request("ما تعريف البيع؟", case_key=None)))
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 503
    assert r.json()["error"] == {"code": "DATABASE_ERROR", "message": "Database is unavailable.",
                                 "details": {}, "retryable": True}


def _retrieval_payload(request_query, auth_filter, rag_type):
    return {"query": request_query, "auth_filter": auth_filter, "rag_type": rag_type, "top_k": 3}


def test_retrieval_legal_returns_citations(client):
    af = {"organization_id": str(uuid4()), "policy": "APPROVED_SOURCES_ONLY"}
    r = client.post("/v1/retrieval/legal", json=_retrieval_payload("فسخ العقد عند عدم التنفيذ", af, "LEGAL"))
    assert r.status_code == 200
    j = r.json()
    assert not j["abstention"] and len(j["citations"]["legal_citations"]) == 3


def test_retrieval_legal_abstains_on_unrelated_query(client):
    af = {"organization_id": str(uuid4()), "policy": "APPROVED_SOURCES_ONLY"}
    r = client.post("/v1/retrieval/legal", json=_retrieval_payload("ما عقوبة السرقة بظروف مشددة", af, "LEGAL"))
    assert r.status_code == 200 and r.json()["abstention"] is True


def test_retrieval_case_with_empty_filter_is_403(client):
    m = manifest("case_001")
    af = {"organization_id": m["organization_id"], "case_id": m["case_id"], "policy": "AUTHORIZED_ONLY"}
    r = client.post("/v1/retrieval/case", json=_retrieval_payload("الإيجار", af, "CASE"))
    assert r.status_code == 403 and r.json()["error"]["code"] == "RETRIEVAL_FILTER_EMPTY"


def test_retrieval_case_is_scoped_to_authorized_versions(client):
    m = manifest("case_001")
    af = {"organization_id": m["organization_id"], "case_id": m["case_id"], "policy": "AUTHORIZED_ONLY",
          "authorized_version_ids": [d["version_id"] for d in m["documents"]]}
    r = client.post("/v1/retrieval/case", json=_retrieval_payload("ما تاريخ استحقاق المبلغ المتبقي من الثمن", af, "CASE"))
    assert r.status_code == 200
    names = {c["document_name"] for c in r.json()["citations"]["case_citations"]}
    assert names and names <= {d["filename"] for d in m["documents"]}


def test_openapi_lists_the_four_endpoints(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/v1/health", "/v1/assistant/query", "/v1/retrieval/legal", "/v1/retrieval/case"} <= set(paths)
