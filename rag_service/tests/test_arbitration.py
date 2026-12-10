"""Tests for Arbitration Law parsing.

The splitter is exercised on synthetic documents that reproduce the heading
shapes, visual-order numbers, furniture, and amendment appendix found in the
PDF, plus corpus tests against the built JSONL.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.ingest.arbitration import (
    ARBITRATION_MAX_ARTICLE,
    _flip_arabic_digit_runs,
    clean_document,
    split_arbitration_articles,
)
from app.ingest.pdf import PdfDocument, PdfPage

ROOT = Path(__file__).resolve().parents[1]
ARBITRATION_JSONL = ROOT / "data" / "processed" / "arbitration_articles.jsonl"
ARBITRATION_MANIFEST = ROOT / "data" / "processed" / "arbitration_manifest.json"


def make_doc(text: str) -> PdfDocument:
    return PdfDocument(
        path=None,  # type: ignore[arg-type]
        pages=[PdfPage(number=1, text=text)],
    )


def test_flips_visual_order_arabic_digit_runs_only():
    # Law 27 of 1994 arrives as "٧٢ لسنة ٤٩٩١".
    assert (
        _flip_arabic_digit_runs("قانون رقم ٧٢ لسنة ٤٩٩١")
        == "قانون رقم ٢٧ لسنة ١٩٩٤"
    )
    # ASCII digits are Latin-context numbers (phones, URLs) and stay untouched.
    assert _flip_arabic_digit_runs("هاتف 33315372") == "هاتف 33315372"
    # A single digit is its own reverse.
    assert _flip_arabic_digit_runs("المادة ٩") == "المادة ٩"


def test_clean_document_drops_running_header_and_page_numbers():
    text = "قانون\n1\nمادة\n(1)\nنص\n2"

    cleaned = clean_document(make_doc(text)).pages[0].text

    assert cleaned == "مادة\n(1)\nنص"


def test_split_handles_all_heading_shapes():
    text = (
        "قانون\n1\n"
        "مادة\n(1)\nنص المادة الأولى\n"
        "مادة\n( 2)\nنص المادة الثانية\n"
        "ما\n( 3 ) دة\nنص المادة الثالثة\n"
        "مادة\n4) (\nنص المادة الرابعة\n"
        "مادة\n5 )\n(\nنص المادة الخامسة\n"
        "2\n"
    )

    articles = split_arbitration_articles(make_doc(text))

    assert [article.number for article in articles] == [1, 2, 3, 4, 5]
    assert articles[0].text.startswith("نص المادة الأولى")
    assert articles[4].text.startswith("نص المادة الخامسة")


def test_split_resolves_reversed_two_digit_headings():
    # Article 10 is stored as "01"; article 13's split heading is "( 31 )".
    text = "".join(
        f"مادة\n({number})\nنص المادة {number}\n" for number in range(1, 10)
    )
    text += "مادة\n( 01 )\nنص المادة العاشرة\n"
    text += "".join(
        f"مادة\n({number})\nنص المادة {number}\n" for number in range(11, 13)
    )
    text += "ما\n( 31 ) دة\nنص المادة الثالثة عشرة\n"
    text += "مادة\n( 41 )\nنص المادة الرابعة عشرة\n"

    articles = split_arbitration_articles(make_doc(text))

    assert [article.number for article in articles] == list(range(1, 15))
    assert articles[12].text.startswith("نص المادة الثالثة عشرة")
    assert articles[13].text.startswith("نص المادة الرابعة عشرة")


def test_split_stops_at_the_amendment_appendix():
    text = (
        "مادة\n(1)\nنص المادة الأولى\n"
        "مادة\n(2)\nنص المادة الثانية\n"
        "30\nقانون رقم\n9\nلسنة\n7991\n"
        "بتعديل بعض أحكام قانون التحكيم في المواد المدنية والتجارية\n"
        "نص قانون التعديل\n"
    )

    articles = split_arbitration_articles(make_doc(text))

    assert [article.number for article in articles] == [1, 2]
    assert "قانون التعديل" not in articles[-1].text
    assert "بتعديل" not in articles[-1].text


@pytest.mark.skipif(
    not ARBITRATION_JSONL.exists(),
    reason="run scripts/build_arbitration.py first",
)
def test_built_corpus_is_complete_and_contiguous():
    records = {}
    with ARBITRATION_JSONL.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                records[record["article_number"]] = record

    assert sorted(records) == list(range(1, ARBITRATION_MAX_ARTICLE + 1))
    first = records[1]
    assert first["legal_source_id"] == "arbitration_law_27_1994"
    assert first["source_type"] == "OTHER_STATUTE"
    assert first["law_number"] == "27"
    assert first["law_year"] == 1994
    assert first["chunk_id"] == "arbitration_law_27_1994:v1.0.0:art-0001"
    assert first["article_text"].strip()


@pytest.mark.skipif(
    not ARBITRATION_JSONL.exists(),
    reason="run scripts/build_arbitration.py first",
)
def test_built_corpus_keeps_known_articles():
    records = {}
    with ARBITRATION_JSONL.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                records[record["article_number"]] = record["article_text"]

    assert "مكتوبا" in records[12] and "باطلا" in records[12]
    assert "عدم قبول الدعوى" in records[13]
    assert "إنهاء مهمته" in records[20]
    assert "ترسل صورة" in records[31]
    assert "حجية الأمر المقضي" in records[55]


@pytest.mark.skipif(
    not ARBITRATION_MANIFEST.exists(),
    reason="run scripts/build_arbitration.py first",
)
def test_manifest_keeps_the_source_pending_review():
    manifest = json.loads(ARBITRATION_MANIFEST.read_text(encoding="utf-8"))

    assert manifest["legal_source_id"] == "arbitration_law_27_1994"
    assert manifest["source_type"] == "OTHER_STATUTE"
    assert manifest["approval_status"] == "PENDING_REVIEW"
    assert manifest["articles_extracted"] == ARBITRATION_MAX_ARTICLE
    assert manifest["missing_articles"] == []
