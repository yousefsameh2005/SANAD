"""Tests for Constitution parsing.

The splitter is exercised on synthetic documents that reproduce the three
heading shapes found in the PDF, plus a corpus test against the built JSONL.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.ingest.constitution import (
    CONSTITUTION_MAX_ARTICLE,
    clean_document,
    resolve_article_number,
    split_constitution_articles,
)
from app.ingest.pdf import PdfDocument, PdfPage

ROOT = Path(__file__).resolve().parents[1]
CONSTITUTION_JSONL = ROOT / "data" / "processed" / "constitution_articles.jsonl"
CONSTITUTION_MANIFEST = ROOT / "data" / "processed" / "constitution_manifest.json"


def make_doc(text: str) -> PdfDocument:
    return PdfDocument(
        path=None,  # type: ignore[arg-type]
        pages=[PdfPage(number=1, text=text)],
    )


def test_resolve_accepts_the_number_that_continues_the_sequence():
    assert resolve_article_number("3", last=2) == 3
    # Reversed form is still accepted for text read by another extractor.
    assert resolve_article_number("32", last=22) == 23
    assert resolve_article_number("٥٧", last=56) == 57


def test_resolve_rejects_implausible_jumps():
    # A body cross-reference such as "مادة 159" must not become a heading.
    assert resolve_article_number("159", last=10) is None


def test_resolve_rejects_numbers_below_the_sequence():
    assert resolve_article_number("2", last=10) is None


def test_resolve_rejects_numbers_beyond_the_constitution():
    assert resolve_article_number(str(CONSTITUTION_MAX_ARTICLE + 1), last=CONSTITUTION_MAX_ARTICLE) is None


def test_clean_document_drops_headers_and_rules():
    text = (
        "دستور جمهورية مصر العربية\n"
        "ـــــــــــــــ\n"
        "- 6 -\n"
        "المادة الأولى\n"
    )

    cleaned = clean_document(make_doc(text)).pages[0].text

    assert cleaned == "المادة الأولى"


def test_split_handles_all_heading_shapes():
    text = (
        "دستور جمهورية مصر العربية\n"
        "- 1 -\n"
        "( مادة1\n"
        ")\n"
        "نص المادة الأولى\n"
        "مادة(\n"
        "2\n"
        ")\n"
        "نص المادة الثانية\n"
        "مادة (3)\n"
        "نص المادة الثالثة\n"
        "مادة)٤(\n"
        "نص المادة الرابعة\n"
    )

    articles = split_constitution_articles(make_doc(text))

    assert [article.number for article in articles] == [1, 2, 3, 4]
    assert "نص المادة الأولى" in articles[0].text
    assert "نص المادة الثانية" in articles[1].text
    assert "نص المادة الثالثة" in articles[2].text
    assert "نص المادة الرابعة" in articles[3].text


def test_split_uses_arabic_indic_numbering():
    text = (
        "مادة (1)\n"
        "نص المادة الأولى\n"
        "مادة (٢)\n"
        "نص المادة الثانية\n"
    )

    articles = split_constitution_articles(make_doc(text))

    assert [article.number for article in articles] == [1, 2]


def test_split_stops_before_the_index():
    text = (
        "مادة (1)\n"
        "نص المادة الأولى\n"
        "مادة (2)\n"
        "نص المادة الثانية\n"
        "الفهرس\n"
        "الموضوع المواد الصفحة\n"
        "الباب الأول 1 - 20 5\n"
    )

    articles = split_constitution_articles(make_doc(text))

    assert [article.number for article in articles] == [1, 2]
    assert "الفهرس" not in articles[-1].text
    assert "الباب الأول" not in articles[-1].text


@pytest.mark.skipif(
    not CONSTITUTION_JSONL.exists(),
    reason="run scripts/build_constitution.py first",
)
def test_built_corpus_is_complete_and_contiguous():
    records = {}
    with CONSTITUTION_JSONL.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                records[record["article_number"]] = record

    assert sorted(records) == list(range(1, CONSTITUTION_MAX_ARTICLE + 1))
    assert records[2]["legal_source_id"] == "constitution_2019"
    assert records[2]["source_type"] == "CONSTITUTION"
    assert records[2]["article_text"].strip()


@pytest.mark.skipif(
    not CONSTITUTION_JSONL.exists(),
    reason="run scripts/build_constitution.py first",
)
def test_built_corpus_restores_known_ligatures():
    records = {}
    with CONSTITUTION_JSONL.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                records[record["article_number"]] = record["article_text"]

    assert "الإسلام دين الدولة" in records[2]
    assert "حرية الفكر والرأى" in records[65]
    assert "لمدة ست سنوات" in records[140]
    assert "الرقابة القضائية على دستورية القوانين" in records[192]


@pytest.mark.skipif(
    not CONSTITUTION_MANIFEST.exists(),
    reason="run scripts/build_constitution.py first",
)
def test_manifest_keeps_the_source_pending_review():
    manifest = json.loads(CONSTITUTION_MANIFEST.read_text(encoding="utf-8"))

    assert manifest["legal_source_id"] == "constitution_2019"
    assert manifest["approval_status"] == "PENDING_REVIEW"
    assert manifest["articles_extracted"] == CONSTITUTION_MAX_ARTICLE
    assert manifest["missing_articles"] == []
