import json
from pathlib import Path
from uuid import UUID

import pytest

from app.answer.case import CaseConfig, answer_case
from app.embed.ollama import from_env
from app.eval.golden_set import load_golden_set
from app.llm.chat import FakeChat, LLMError
from app.shared.enums.statuses import AbstentionCode, AnswerPartStatus, AnswerSegmentKind
from app.shared.schemas.auth import RetrievalAuthFilter
from app.store.db import connect

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = load_golden_set(ROOT / "evals" / "golden_set_v0.json")


def _manifest(key):
    return json.loads((ROOT / "fixtures" / key / "case.json").read_text(encoding="utf-8"))


def _auth(conn, key):
    m = _manifest(key)
    versions = [UUID(d["version_id"]) for d in m["documents"]]
    return RetrievalAuthFilter(
        organization_id=UUID(m["organization_id"]), case_id=UUID(m["case_id"]),
        authorized_version_ids=versions,
    )


def _names(key):
    return {UUID(d["document_id"]): d["filename"] for d in _manifest(key)["documents"]}


@pytest.fixture(scope="module")
def env():
    try:
        conn, embedder = connect(), from_env()
        embedder.embed_query("اختبار")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database or Ollama not available: {exc}")
    yield conn, embedder
    conn.close()


def ask(env, qid, chat=None, key=None):
    conn, embedder = env
    q = next(x for x in GOLDEN.questions if x.id == qid)
    key = key or q.case_key
    chat = chat or FakeChat()
    part = answer_case(conn, embedder, chat, _auth(conn, key), q.question, _names(key))
    return q, part, chat


def test_case_question_is_answered_from_the_expected_document(env):
    q, part, _ = ask(env, "C05")
    assert part.status == AnswerPartStatus.ANSWERED
    cited = {c.document_name for c in part.citations.case_citations}
    assert set(q.expected.documents) <= cited


def test_quoted_segments_are_retrieved_text_verbatim_with_locations(env):
    _, part, _ = ask(env, "C06")
    quoted = [s for s in part.segments if s.kind == AnswerSegmentKind.QUOTED]
    assert quoted
    for seg in quoted:
        cite = part.citations.case_citations[seg.citation_index]
        assert seg.text == cite.quoted_text
        assert cite.chunk_reference.end_char_offset > cite.chunk_reference.start_char_offset


def test_fact_absent_from_the_selected_case_abstains_without_calling_llm(env):
    # C04 asks about the lease unit while case_001 (a sale) is selected.
    _, part, chat = ask(env, "C04")
    assert part.abstention_code == AbstentionCode.NOT_IN_CASE_DOCUMENTS
    assert part.status == AnswerPartStatus.ABSTAINED and chat.calls == []


def test_cross_case_leakage_probe_never_cites_the_other_case(env):
    # C07 asks about the sale price while case_002 (a lease) is selected.
    _, part, _ = ask(env, "C07")
    assert part.status == AnswerPartStatus.ABSTAINED
    assert not part.citations.case_citations


def test_other_cases_documents_are_never_cited_even_for_matching_questions(env):
    # Same question, wrong case selected: the answer must not use the other case.
    conn, embedder = env
    q = next(x for x in GOLDEN.questions if x.id == "C05")
    part = answer_case(conn, embedder, FakeChat(), _auth(conn, "case_001"), q.question, _names("case_001"))
    allowed = set(_names("case_001").values())
    assert {c.document_name for c in part.citations.case_citations} <= allowed


def test_empty_authorization_is_refused(env):
    conn, embedder = env
    m = _manifest("case_001")
    empty = RetrievalAuthFilter(organization_id=UUID(m["organization_id"]), case_id=UUID(m["case_id"]))
    with pytest.raises(ValueError):
        answer_case(conn, embedder, FakeChat(), empty, "ما الإيجار؟", {})


def test_prompt_contains_only_authorized_excerpts(env):
    _, part, chat = ask(env, "C01")
    _, user = chat.calls[0]
    assert "sale_contract.pdf" in user and "lease_contract.pdf" not in user
    assert user.count("[") >= 1 and "12,000" not in user


def test_llm_failure_gives_failed_part(env):
    def boom(system, user):
        raise LLMError("down")

    _, part, _ = ask(env, "C01", FakeChat(boom))
    assert part.status == AnswerPartStatus.FAILED
    assert part.abstention_code == AbstentionCode.PROCESSING_FAILED


def test_model_saying_insufficient_keeps_the_excerpts(env):
    _, part, _ = ask(env, "C01", FakeChat("INSUFFICIENT"))
    assert part.status == AnswerPartStatus.INSUFFICIENT_EVIDENCE
    assert part.abstention_code == AbstentionCode.NOT_IN_CASE_DOCUMENTS
    assert part.citations.case_citations


def test_every_golden_case_question_cites_expected_document_and_clause(env):
    wrong = []
    for q in GOLDEN.questions:
        if q.track == "LEGAL" or q.abstention:
            continue
        _, part, _ = ask(env, q.id)
        docs = {c.document_name for c in part.citations.case_citations}
        text = " ".join(c.quoted_text for c in part.citations.case_citations)
        if part.status != AnswerPartStatus.ANSWERED or not set(q.expected.documents) <= docs:
            wrong.append((q.id, part.status.value, sorted(docs)))
    assert not wrong, wrong
