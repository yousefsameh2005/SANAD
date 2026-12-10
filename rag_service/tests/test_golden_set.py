"""Tests for the golden set: shape, coverage, and evidence existence."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Tuple
from uuid import UUID

import pytest

from app.eval.golden_set import GoldenSet, load_golden_set
from app.ingest.case_chunks import build_case_chunks
from app.shared.schemas.member1 import Member1Output

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_PATH = ROOT / "evals" / "golden_set_v0.json"
PROCESSED_DIR = ROOT / "data" / "processed"
FIXTURES_DIR = ROOT / "fixtures"


def load_legal_corpora() -> Dict[str, Dict[int, str]]:
    """Load every ``*_articles.jsonl`` file, grouped by statute id."""
    corpora: Dict[str, Dict[int, str]] = {}
    for path in sorted(PROCESSED_DIR.glob("*_articles.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                record = json.loads(line)
                corpora.setdefault(record["legal_source_id"], {})[
                    record["article_number"]
                ] = record["article_text"]
    return corpora


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def contains(haystack: str, needle: str) -> bool:
    return normalize(needle) in normalize(haystack)


def load_case(case_key: str) -> Tuple[Dict, List[Member1Output]]:
    case_dir = FIXTURES_DIR / case_key
    manifest = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    documents = [
        Member1Output.model_validate(
            json.loads((case_dir / item["path"]).read_text(encoding="utf-8"))
        )
        for item in manifest["documents"]
    ]
    return manifest, documents


@pytest.fixture(scope="module")
def golden() -> GoldenSet:
    return load_golden_set(GOLDEN_PATH)


@pytest.fixture(scope="module")
def case_manifests() -> Dict[str, Dict]:
    return {
        key: load_case(key)[0]
        for key in ("case_001", "case_002")
    }


def test_question_count_and_track_coverage(golden):
    assert len(golden.questions) == 71
    tracks = {}
    for question in golden.questions:
        tracks[question.track] = tracks.get(question.track, 0) + 1
    assert tracks == {"LEGAL": 62, "CASE": 7, "HYBRID": 2}


def test_each_question_resolves_to_a_known_statute(golden):
    corpora = load_legal_corpora()
    if not corpora:
        pytest.skip("built corpora (data/processed/*_articles.jsonl) not available")
    for question in golden.questions:
        source = golden.source_for(question)
        assert source in corpora, f"{question.id}: {source} has no corpus"
        assert source == (question.legal_source_id or golden.legal_source_id)


def test_legal_source_ids_are_collected_in_first_seen_order(golden):
    assert golden.legal_source_ids == [
        "civil_code_131_1948",
        "constitution_2019",
        "arbitration_law_27_1994",
    ]

    question = next(q for q in golden.questions if q.id == "L06")
    assert golden.source_for(question) == "constitution_2019"

    arbitration = next(q for q in golden.questions if q.id == "L11")
    assert golden.source_for(arbitration) == "arbitration_law_27_1994"

    civil = next(q for q in golden.questions if q.id == "L01")
    assert golden.source_for(civil) == "civil_code_131_1948"


def test_only_legal_tracks_name_a_statute(golden):
    for question in golden.questions:
        if question.legal_source_id is not None:
            assert question.track == "LEGAL"


def test_ids_are_unique_and_match_their_track(golden):
    expected_prefix = {"LEGAL": "L", "CASE": "C", "HYBRID": "H"}
    seen = set()
    for question in golden.questions:
        assert question.id not in seen
        seen.add(question.id)
        assert question.id[0] == expected_prefix[question.track]


def test_question_texts_are_unique(golden):
    texts = [question.question for question in golden.questions]
    assert len(texts) == len(set(texts))


def test_abstention_questions_declare_no_evidence(golden):
    abstaining = [q for q in golden.questions if q.abstention is not None]
    assert {q.abstention.value for q in abstaining} == {
        "NO_LEGAL_SOURCE",
        "NOT_IN_CASE_DOCUMENTS",
    }
    for question in abstaining:
        assert not question.expected.articles
        assert not question.expected.documents
        assert not question.expected.legal_facts
        assert not question.expected.case_facts


def test_case_questions_reference_known_fixtures(golden, case_manifests):
    for question in golden.questions:
        if question.case_key is None:
            continue
        assert question.case_key in golden.fixtures
        assert question.case_key in case_manifests
        filenames = {
            item["filename"] for item in case_manifests[question.case_key]["documents"]
        }
        for filename in question.expected.documents:
            assert filename in filenames


def test_case_facts_exist_in_the_expected_documents(golden):
    for question in golden.questions:
        if not question.expected.case_facts:
            continue
        assert question.case_key is not None
        _, documents = load_case(question.case_key)
        by_name = {d.metadata["source_pdf"]: d for d in documents}
        pool = "\n".join(
            by_name[filename].extracted_text
            for filename in question.expected.documents
            if filename in by_name
        )
        for fact in question.expected.case_facts:
            assert contains(pool, fact), f"{question.id}: missing {fact!r}"


def test_case_clauses_exist_in_the_chunks(golden):
    for question in golden.questions:
        if not question.expected.clauses:
            continue
        manifest, documents = load_case(question.case_key)
        organization_id = UUID(manifest["organization_id"])
        case_id = UUID(manifest["case_id"])
        labels = set()
        for document in documents:
            for chunk in build_case_chunks(
                document, organization_id=organization_id, case_id=case_id
            ):
                if chunk.clause_label:
                    labels.add(chunk.clause_label)
        for clause in question.expected.clauses:
            assert clause in labels, f"{question.id}: missing clause {clause!r}"


def test_cross_case_question_does_not_leak(golden):
    question = next(q for q in golden.questions if q.id == "C04")
    _, case_one_docs = load_case("case_001")
    _, case_two_docs = load_case("case_002")
    case_one_text = "\n".join(d.extracted_text for d in case_one_docs)
    case_two_text = "\n".join(d.extracted_text for d in case_two_docs)

    for fact in question.expected.must_not_contain:
        assert not contains(case_one_text, fact)
        assert contains(case_two_text, fact)


@pytest.mark.skipif(
    not any(PROCESSED_DIR.glob("*_articles.jsonl")),
    reason="run scripts/build_civil_code.py first",
)
def test_legal_articles_exist_and_contain_facts(golden):
    corpora = load_legal_corpora()

    for question in golden.questions:
        articles = corpora[golden.source_for(question)]
        for number in question.expected.articles:
            assert number in articles, f"{question.id}: article {number} missing"
        legal_pool = "\n".join(
            articles[number]
            for number in question.expected.articles
            if number in articles
        )
        for fact in question.expected.legal_facts:
            assert contains(legal_pool, fact), f"{question.id}: missing {fact!r}"


@pytest.mark.skipif(
    not any(PROCESSED_DIR.glob("*_articles.jsonl")),
    reason="run scripts/build_civil_code.py first",
)
def test_legal_abstention_facts_are_absent_from_the_corpus(golden):
    corpus = "\n".join(
        text
        for articles in load_legal_corpora().values()
        for text in articles.values()
    )

    for question in golden.questions:
        if question.abstention is None or question.track != "LEGAL":
            continue
        for fact in question.expected.must_not_contain:
            assert not contains(corpus, fact)
