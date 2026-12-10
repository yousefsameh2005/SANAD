"""Contract tests for Case RAG ingestion (CaseRAGIngestInput -> index -> output)."""
import hashlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))

from app.api.main import app, get_services  # noqa: E402
from app.answer.pipeline import Services  # noqa: E402
from app.ingest.case_rag import IngestError, ingest_case  # noqa: E402
from app.llm.chat import FakeChat  # noqa: E402
from app.shared.schemas.auth import AuthContext, AuthorizedDocumentVersion  # noqa: E402
from app.shared.schemas.documents import DocumentChunk  # noqa: E402
from app.shared.schemas.member4 import CaseRAGIngestInput, PageText  # noqa: E402
from app.store.db import connect  # noqa: E402


class HashEmbedder:
    model = "test-hash"

    def embed_texts(self, texts):
        out = []
        for t in texts:
            h = hashlib.sha256(t.encode()).digest()
            out.append([(h[i % 32] - 128) / 128 for i in range(1024)])
        return out


@pytest.fixture
def conn():
    try:
        c = connect()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database not available: {exc}")
    yield c
    c.rollback()
    c.close()


def make_input(org=None, case=None, texts=("البند الأول: الثمن مليون جنيه.", "البند الثاني: التسليم في يونيو."),
               doc=None, version=None, job=None):
    org, case, doc, version = org or uuid4(), case or uuid4(), doc or uuid4(), version or uuid4()
    chunks = []
    pos = 0
    for i, t in enumerate(texts):
        chunks.append(DocumentChunk(
            version_id=version, document_id=doc, chunk_index=i, content=t, token_count=5,
            page_start=1, page_end=1, start_char_offset=pos, end_char_offset=pos + len(t),
            metadata={"document_name": "عقد بيع.pdf", "document_type": "CONTRACT"}))
        pos += len(t) + 1
    page = PageText(document_id=doc, version_id=version, page_number=1, text="\n".join(texts),
                    raw_text="\n".join(texts))
    now = datetime.now(timezone.utc)
    auth = AuthContext(
        organization_id=org, case_id=case, user_id=uuid4(), case_membership_verified=True,
        authorized_document_versions=[AuthorizedDocumentVersion(document_id=doc, document_version_id=version)],
        expires_at=now + timedelta(hours=1), signature="sig")
    return CaseRAGIngestInput(
        job_id=job or uuid4(), organization_id=org, case_id=case, chunks=chunks, page_texts=[page],
        authorized_document_versions=auth.authorized_document_versions, auth_context=auth)


def count(conn, case):
    return conn.execute("SELECT count(*) FROM case_chunks WHERE case_id=%s", (case,)).fetchone()[0]


def cleanup(conn, inp):
    conn.execute("DELETE FROM case_chunks WHERE case_id=%s", (inp.case_id,))
    conn.execute("DELETE FROM ingest_jobs WHERE job_id=%s", (inp.job_id,))
    conn.commit()


def test_ingest_indexes_chunks_with_name_and_offsets(conn):
    inp = make_input()
    try:
        out = ingest_case(conn, HashEmbedder(), inp, embedding_model="test-hash")
        assert out.chunk_count == 2 and out.case_document_count == 1
        assert out.processing_status.value == "COMPLETED"
        row = conn.execute("SELECT document_name, page_number, start_char, clause_label FROM case_chunks "
                           "WHERE case_id=%s ORDER BY start_char LIMIT 1", (inp.case_id,)).fetchone()
        assert row[0] == "عقد بيع.pdf" and row[1] == 1 and row[2] == 0 and row[3]
    finally:
        cleanup(conn, inp)


def test_same_job_id_is_idempotent(conn):
    inp = make_input()
    try:
        first = ingest_case(conn, HashEmbedder(), inp, embedding_model="test-hash")
        second = ingest_case(conn, HashEmbedder(), inp, embedding_model="test-hash")
        assert first.chunk_count == second.chunk_count and count(conn, inp.case_id) == 2
    finally:
        cleanup(conn, inp)


def test_new_version_supersedes_only_that_documents_old_chunks(conn):
    a = make_input()
    b = make_input(org=a.organization_id, case=a.case_id)  # another document, same case
    a2 = make_input(org=a.organization_id, case=a.case_id, doc=a.chunks[0].document_id,
                    texts=("البند الأول: الثمن مليونان جنيه.",))
    try:
        for i in (a, b):
            ingest_case(conn, HashEmbedder(), i, embedding_model="test-hash")
        assert count(conn, a.case_id) == 4
        ingest_case(conn, HashEmbedder(), a2, embedding_model="test-hash")
        assert count(conn, a.case_id) == 3  # a: 2 -> 1, b untouched
    finally:
        for i in (a, b, a2):
            cleanup(conn, i)


def test_offsets_beyond_page_text_are_rejected_and_nothing_is_indexed(conn):
    inp = make_input()
    inp.page_texts[0].raw_text = "قصير"
    try:
        with pytest.raises(IngestError) as e:
            ingest_case(conn, HashEmbedder(), inp, embedding_model="test-hash")
        assert e.value.code.value == "VALIDATION_ERROR" and count(conn, inp.case_id) == 0
    finally:
        cleanup(conn, inp)


def test_chunk_id_owned_by_another_case_is_refused(conn):
    victim = make_input()
    attacker = make_input()
    attacker.chunks[0].id = victim.chunks[0].id
    try:
        ingest_case(conn, HashEmbedder(), victim, embedding_model="test-hash")
        with pytest.raises(IngestError) as e:
            ingest_case(conn, HashEmbedder(), attacker, embedding_model="test-hash")
        assert e.value.code.value == "CROSS_TENANT_ACCESS_DENIED"
        assert count(conn, victim.case_id) == 2 and count(conn, attacker.case_id) == 0
    finally:
        cleanup(conn, victim)
        cleanup(conn, attacker)


def test_contract_rejects_chunk_from_unauthorized_version():
    inp = make_input()
    data = inp.model_dump(mode="json")
    data["chunks"][0]["version_id"] = str(uuid4())
    with pytest.raises(ValueError):
        CaseRAGIngestInput.model_validate(data)


def test_contract_rejects_mismatched_case():
    inp = make_input()
    data = inp.model_dump(mode="json")
    data["case_id"] = str(uuid4())
    with pytest.raises(ValueError):
        CaseRAGIngestInput.model_validate(data)


def test_endpoint_ingests_and_maps_contract_errors(conn, monkeypatch):
    monkeypatch.delenv("SANAD_SERVICE_TOKEN", raising=False)
    inp = make_input()
    app.dependency_overrides[get_services] = lambda: Services(
        conn, HashEmbedder(), FakeChat(), {}, {}, legal_approved_only=False)
    client = TestClient(app, raise_server_exceptions=False)
    try:
        r = client.post("/v1/ingest/case", json=inp.model_dump(mode="json"))
        assert r.status_code == 200 and r.json()["chunk_count"] == 2
        bad = inp.model_dump(mode="json")
        bad["case_id"] = str(uuid4())
        r = client.post("/v1/ingest/case", json=bad)
        assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    finally:
        app.dependency_overrides.clear()
        cleanup(conn, inp)


def _with_facts(inp, dismissed=False, foreign_doc=False):
    from app.shared.enums.statuses import (EntityType, EntityValueType, FactState, FindingReviewStatus,
                                           FindingSeverity, FindingType, ReviewStatus)
    from app.shared.schemas.entities import ExtractedEntity
    from app.shared.schemas.evidence import EvidenceReference, SourceLocation
    from app.shared.schemas.findings import Finding
    doc, ver = inp.chunks[0].document_id, inp.chunks[0].version_id
    loc = SourceLocation(document_id=uuid4() if foreign_doc else doc, version_id=ver, page_number=1)
    ref = EvidenceReference(evidence_id=uuid4(), source_location=loc)
    ent = ExtractedEntity(
        organization_id=inp.organization_id, case_id=inp.case_id, document_id=doc, version_id=ver,
        processing_run_id=uuid4(), field_key="seller_name", entity_type=EntityType.PERSON_NAME,
        value_type=EntityValueType.PERSON, value="محمود حسن", raw_value="محمود حسن", confidence=0.9,
        review_status=ReviewStatus.LAWYER_VERIFIED, state=FactState.APPROVED,
        evidence_references=[ref], page_number=1)
    kw = dict(review_status=FindingReviewStatus.DISMISSED, reviewed_by=uuid4(),
              reviewed_at=datetime.now(timezone.utc)) if dismissed else {}
    fnd = Finding(
        organization_id=inp.organization_id, case_id=inp.case_id, analysis_run_id=uuid4(),
        finding_type=FindingType.DATE_CONFLICT, severity=FindingSeverity.HIGH,
        title="تعارض في تاريخ التسليم", description="العقد يحدد يونيو والإنذار يذكر يوليو.",
        confidence=0.8, rule_id="r1", rule_version="1", evidence_references=[ref], **kw)
    data = inp.model_dump(mode="json")
    data["approved_entities"] = [ent.model_dump(mode="json")]
    data["verified_findings"] = [fnd.model_dump(mode="json")]
    return CaseRAGIngestInput.model_validate(data)


def test_entities_and_findings_are_indexed_as_cited_chunks(conn):
    inp = _with_facts(make_input())
    try:
        out = ingest_case(conn, HashEmbedder(), inp, embedding_model="test-hash")
        assert out.entity_count == 1 and out.chunk_count == 2
        rows = dict(conn.execute("SELECT chunk_type, content FROM case_chunks WHERE case_id=%s "
                                 "AND chunk_type IN ('ENTITY','FINDING')", (inp.case_id,)).fetchall())
        assert rows["ENTITY"] == "seller_name: محمود حسن" and "تعارض" in rows["FINDING"]
    finally:
        cleanup(conn, inp)


def test_dismissed_finding_is_not_indexed(conn):
    inp = _with_facts(make_input(), dismissed=True)
    try:
        ingest_case(conn, HashEmbedder(), inp, embedding_model="test-hash")
        assert conn.execute("SELECT count(*) FROM case_chunks WHERE case_id=%s AND chunk_type='FINDING'",
                            (inp.case_id,)).fetchone()[0] == 0
    finally:
        cleanup(conn, inp)


def test_finding_citing_unauthorized_document_is_rejected_atomically(conn):
    inp = _with_facts(make_input(), foreign_doc=True)
    try:
        with pytest.raises(IngestError):
            ingest_case(conn, HashEmbedder(), inp, embedding_model="test-hash")
        assert count(conn, inp.case_id) == 0
    finally:
        cleanup(conn, inp)


def test_answer_cites_derived_facts_but_never_quotes_them(conn):
    from app.answer.case import answer_case
    from app.embed.ollama import from_env
    from app.shared.schemas.auth import RetrievalAuthFilter
    try:
        embedder = from_env()
        embedder.embed_query("اختبار")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Ollama not available: {exc}")
    inp = _with_facts(make_input(texts=("البند الأول: يلتزم البائع بتسليم الشقة في يونيو 2025.",)))
    try:
        ingest_case(conn, embedder, inp, embedding_model="bge-m3")
        auth = RetrievalAuthFilter(
            organization_id=inp.organization_id, case_id=inp.case_id,
            authorized_version_ids=[inp.chunks[0].version_id])
        chat = FakeChat("البائع هو محمود حسن [1].")
        part = answer_case(conn, embedder, chat, auth, "من هو البائع؟", {})
        types = {c.quoted_text for c in part.citations.case_citations}
        assert "seller_name: محمود حسن" in types  # the fact is retrievable and cited
        quoted = [s.text for s in part.segments if s.kind.value == "QUOTED"]
        assert "seller_name: محمود حسن" not in quoted
        assert any("حقيقة معتمدة" in u for _, u in chat.calls[:1])
    finally:
        cleanup(conn, inp)


def test_delete_document_removes_only_that_document_and_is_scoped(conn):
    from app.ingest.case_rag import CaseDocumentDeleteRequest, delete_case_document
    a = make_input()
    b = make_input(org=a.organization_id, case=a.case_id)
    other = make_input()  # different case entirely
    doc_a = a.chunks[0].document_id

    def req(inp, doc):
        return CaseDocumentDeleteRequest(organization_id=inp.organization_id, case_id=inp.case_id,
                                         document_id=doc, auth_context=inp.auth_context)
    try:
        for i in (a, b, other):
            ingest_case(conn, HashEmbedder(), i, embedding_model="test-hash")
        # a document id from another case deletes nothing
        assert delete_case_document(conn, req(a, other.chunks[0].document_id)).deleted_chunks == 0
        assert count(conn, other.case_id) == 2
        assert delete_case_document(conn, req(a, doc_a)).deleted_chunks == 2
        assert count(conn, a.case_id) == 2  # document b remains
        assert delete_case_document(conn, req(a, doc_a)).deleted_chunks == 0  # idempotent
    finally:
        for i in (a, b, other):
            cleanup(conn, i)


def test_delete_request_must_match_auth_context():
    from app.ingest.case_rag import CaseDocumentDeleteRequest
    inp = make_input()
    with pytest.raises(ValueError):
        CaseDocumentDeleteRequest(organization_id=inp.organization_id, case_id=uuid4(),
                                  document_id=uuid4(), auth_context=inp.auth_context)


def test_delete_endpoint(conn, monkeypatch):
    monkeypatch.delenv("SANAD_SERVICE_TOKEN", raising=False)
    inp = make_input()
    app.dependency_overrides[get_services] = lambda: Services(
        conn, HashEmbedder(), FakeChat(), {}, {}, legal_approved_only=False)
    client = TestClient(app, raise_server_exceptions=False)
    try:
        ingest_case(conn, HashEmbedder(), inp, embedding_model="test-hash")
        body = {"organization_id": str(inp.organization_id), "case_id": str(inp.case_id),
                "document_id": str(inp.chunks[0].document_id),
                "auth_context": inp.auth_context.model_dump(mode="json")}
        r = client.post("/v1/ingest/case/delete-document", json=body)
        assert r.status_code == 200 and r.json()["deleted_chunks"] == 2
        body["case_id"] = str(uuid4())
        assert client.post("/v1/ingest/case/delete-document", json=body).status_code == 422
    finally:
        app.dependency_overrides.clear()
        cleanup(conn, inp)
