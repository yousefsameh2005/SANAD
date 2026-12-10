from pathlib import Path

import pytest

from app.answer.citations import load_source_infos
from app.answer.legal import answer_legal
from app.embed.ollama import from_env
from app.eval.golden_set import load_golden_set
from app.llm.chat import FakeChat, LLMError
from app.shared.enums.statuses import AbstentionCode, AnswerPartStatus, AnswerSegmentKind
from app.store.db import connect

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = load_golden_set(ROOT / "evals" / "golden_set_v0.json")
INFOS = load_source_infos(ROOT / "data" / "processed")


@pytest.fixture(scope="module")
def env():
    try:
        conn = connect()
        embedder = from_env()
        embedder.embed_query("اختبار")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database or Ollama not available: {exc}")
    yield conn, embedder
    conn.close()


def ask(env, qid, chat=None):
    conn, embedder = env
    q = next(x for x in GOLDEN.questions if x.id == qid)
    chat = chat or FakeChat()
    part = answer_legal(
        conn, embedder, chat, INFOS, q.question,
        source_ids=[GOLDEN.source_for(q)], config=_dev_config(),
    )
    return q, part, chat


def _dev_config():
    from app.answer.legal import LegalConfig
    return LegalConfig(approved_only=False)  # corpora are PENDING_REVIEW in dev


def test_legal_question_is_answered_with_expected_article_cited(env):
    q, part, _ = ask(env, "L01")
    assert part.status == AnswerPartStatus.ANSWERED
    cited = {c.article_number for c in part.citations.legal_citations}
    assert str(q.expected.articles[0]) in cited


def test_quoted_segments_are_retrieved_text_verbatim(env):
    _, part, _ = ask(env, "L07")
    quoted = [s for s in part.segments if s.kind == AnswerSegmentKind.QUOTED]
    assert quoted
    for seg in quoted:
        assert seg.text == part.citations.legal_citations[seg.citation_index].quoted_text


def test_prompt_contains_only_retrieved_articles(env):
    _, part, chat = ask(env, "L12")
    _, user = chat.calls[0]
    for c in part.citations.legal_citations:
        assert f"المادة {c.article_number}" in user
    assert user.count(" - المادة ") == len(part.citations.legal_citations)


def test_out_of_corpus_question_abstains_before_calling_the_llm(env):
    _, part, chat = ask(env, "L05")
    assert part.status == AnswerPartStatus.ABSTAINED
    assert part.abstention_code == AbstentionCode.NO_LEGAL_SOURCE
    assert chat.calls == []


def test_model_saying_insufficient_becomes_insufficient_evidence(env):
    _, part, _ = ask(env, "L01", FakeChat("INSUFFICIENT"))
    assert part.status == AnswerPartStatus.INSUFFICIENT_EVIDENCE
    assert part.abstention_code == AbstentionCode.LOW_CONFIDENCE


def test_llm_failure_gives_failed_part_not_a_guess(env):
    def boom(system, user):
        raise LLMError("down")

    _, part, _ = ask(env, "L01", FakeChat(boom))
    assert part.status == AnswerPartStatus.FAILED
    assert part.abstention_code == AbstentionCode.PROCESSING_FAILED


def test_invented_reference_markers_are_removed(env):
    _, part, _ = ask(env, "L01", FakeChat("حسب [1] و[9] يلزم التنفيذ."))
    assert "[9]" not in part.answer and "[1]" in part.answer


def test_every_golden_legal_question_is_answered_with_correct_article(env):
    wrong = []
    for q in GOLDEN.questions:
        if q.track != "LEGAL" or q.abstention:
            continue
        _, part, _ = ask(env, q.id)
        cited = {c.article_number for c in part.citations.legal_citations}
        if part.status != AnswerPartStatus.ANSWERED or str(q.expected.articles[0]) not in cited:
            wrong.append((q.id, part.status.value, sorted(cited)))
    assert not wrong, wrong


def _by_system(yes_no_reply: str, second_reply: str):
    """FakeChat that answers the generation prompt and the verifier differently."""
    from app.answer.verify import VERIFY_SYSTEM

    def reply(system, user):
        return second_reply if system == VERIFY_SYSTEM else yes_no_reply

    return FakeChat(reply)


def test_verifier_disagreement_withholds_stance_but_keeps_articles(env):
    _, part, chat = ask(env, "L38", _by_system("نعم، يبطل.", "لا"))
    assert part.status == AnswerPartStatus.INSUFFICIENT_EVIDENCE
    assert part.abstention_code == AbstentionCode.LOW_CONFIDENCE
    assert part.citations.legal_citations
    assert any(s.kind == AnswerSegmentKind.QUOTED for s in part.segments)
    assert len(chat.calls) == 2


def test_verifier_agreement_keeps_the_answer(env):
    _, part, _ = ask(env, "L38", _by_system("نعم، يلتزم.", "نعم"))
    assert part.status == AnswerPartStatus.ANSWERED


def test_unclear_verifier_never_blocks_an_answer(env):
    _, part, _ = ask(env, "L38", _by_system("نعم، يلتزم.", "غير واضح"))
    assert part.status == AnswerPartStatus.ANSWERED


def test_non_yes_no_answer_is_not_verified(env):
    _, part, chat = ask(env, "L01", FakeChat("المدة ثلاث سنوات [1]."))
    assert part.status == AnswerPartStatus.ANSWERED and len(chat.calls) == 1


def test_negative_wording_in_a_non_yes_no_question_is_not_verified(env):
    # L16 starts with "ما": an answer beginning "لا يجوز" must not be second-guessed.
    _, part, chat = ask(env, "L16", _by_system("لا يجوز ذلك وفق [1].", "نعم"))
    assert part.status == AnswerPartStatus.ANSWERED and len(chat.calls) == 1


def test_yes_no_stance_reads_only_the_best_article(env):
    _, part, chat = ask(env, "L30")
    _, user = chat.calls[0]
    assert user.count(" - المادة ") == 1
    assert len(part.citations.legal_citations) == 3  # the others stay as cited support
    assert part.citations.legal_citations[0].article_number == "23"


def test_mixed_yes_no_never_calls_the_model_for_a_stance(env):
    from app.answer.legal import LegalConfig

    conn, embedder = env
    chat = FakeChat("نعم")
    part = answer_legal(conn, embedder, chat, INFOS, "هل يحق للبائع فسخ العقد إذا تأخر المشتري؟",
                        config=LegalConfig(approved_only=False, commit_to_stance=False, context_articles=5))
    assert part.status == AnswerPartStatus.INSUFFICIENT_EVIDENCE and chat.calls == []
