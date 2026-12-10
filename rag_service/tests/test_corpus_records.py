"""Tests for the JSONL article record contract (no PDF needed)."""

import json

from app.ingest.articles import LegalArticle
from app.ingest.corpus import (
    RECORD_FIELDS,
    LegalSourceMeta,
    article_chunk_id,
    build_article_record,
    missing_article_numbers,
    repealed_numbers,
)
from app.shared.enums.statuses import LegalSourceType

SOURCE = LegalSourceMeta(
    legal_source_id="civil_code_131_1948",
    law_name="القانون المدني",
    law_number="131",
    law_year=1948,
    source_type=LegalSourceType.CIVIL_CODE,
    corpus_version="1.0.0",
)

ARTICLE = LegalArticle(number=7, text="مدة الإيجار", page_start=2, page_end=3)


def test_record_has_exactly_the_contract_fields():
    record = build_article_record(SOURCE, ARTICLE)
    assert tuple(record.keys()) == RECORD_FIELDS


def test_record_carries_legal_identity():
    record = build_article_record(SOURCE, ARTICLE)
    assert record["corpus_type"] == "LEGAL"
    assert record["source_type"] == "CIVIL_CODE"
    assert record["legal_source_id"] == "civil_code_131_1948"
    assert record["corpus_version"] == "1.0.0"
    assert record["law_year"] == 1948


def test_record_maps_article_body_and_pages():
    record = build_article_record(SOURCE, ARTICLE)
    assert record["article_number"] == 7
    assert record["article_text"] == "مدة الإيجار"
    assert record["page_number"] == 2
    assert record["page_end"] == 3


def test_chunk_id_is_stable_and_zero_padded():
    assert article_chunk_id(SOURCE, 7) == "civil_code_131_1948:v1.0.0:art-0007"
    assert article_chunk_id(SOURCE, 7) == article_chunk_id(SOURCE, 7)
    assert article_chunk_id(SOURCE, 1148) == "civil_code_131_1948:v1.0.0:art-1148"


def test_record_round_trips_arabic_without_escaping():
    record = build_article_record(SOURCE, ARTICLE)
    line = json.dumps(record, ensure_ascii=False)
    assert "مدة الإيجار" in line
    assert json.loads(line) == record


def test_repealed_ranges_expand_to_numbers():
    assert repealed_numbers([(54, 56), (389, 390)]) == {54, 55, 56, 389, 390}


def test_missing_numbers_ignore_extracted_and_repealed():
    present = [1, 2, 3, 5]
    repealed = {4}
    assert missing_article_numbers(present, repealed, highest=6) == [6]


def test_missing_numbers_can_be_empty():
    assert missing_article_numbers([1, 3], {2}, highest=3) == []
