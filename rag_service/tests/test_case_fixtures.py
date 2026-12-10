"""Tests for the synthetic Case RAG fixture (`fixtures/case_001`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple

import pytest

from app.shared.enums.statuses import LegalDocumentType
from app.shared.schemas.member1 import Member1Output

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "case_001"

EXPECTED_DOCUMENTS = {
    "sale_contract.pdf": (LegalDocumentType.SALE_CONTRACT, 2),
    "official_notice.pdf": (LegalDocumentType.OFFICIAL_NOTICE, 1),
    "power_of_attorney.pdf": (LegalDocumentType.POWER_OF_ATTORNEY, 1),
    "national_id.pdf": (LegalDocumentType.NATIONAL_ID, 1),
}


@pytest.fixture(scope="module")
def manifest() -> Dict:
    return json.loads((FIXTURE_DIR / "case.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def documents() -> Dict[str, Member1Output]:
    loaded: Dict[str, Member1Output] = {}
    for path in (FIXTURE_DIR / "m1_output").glob("*.json"):
        raw = json.loads(path.read_text(encoding="utf-8"))
        loaded[raw["metadata"]["source_pdf"]] = Member1Output.model_validate(raw)
    return loaded


def test_manifest_lists_every_generated_document(manifest, documents):
    assert set(manifest["documents"][0]) >= {"document_id", "document_type", "path"}
    listed = {item["filename"] for item in manifest["documents"]}
    assert listed == set(documents)


def test_manifest_ids_match_document_files(manifest, documents):
    for item in manifest["documents"]:
        document = documents[item["filename"]]
        assert str(document.document_id) == item["document_id"]
        assert str(document.version_id) == item["version_id"]


def test_document_types_and_page_counts(documents):
    assert set(documents) == set(EXPECTED_DOCUMENTS)
    for filename, (expected_type, expected_pages) in EXPECTED_DOCUMENTS.items():
        assert documents[filename].document_type == expected_type
        assert documents[filename].page_count == expected_pages


def test_page_texts_align_with_pages(documents):
    for document in documents.values():
        assert document.page_texts == [page.text for page in document.pages]
        assert document.extracted_text == "\n\n".join(document.page_texts)


def test_block_offsets_slice_the_exact_text(documents):
    for filename, document in documents.items():
        for page in document.pages:
            assert [block.reading_order for block in page.blocks] == list(
                range(len(page.blocks))
            )
            for block in page.blocks:
                assert block.offset_basis.value == "PAGE_RAW_TEXT", filename
                assert block.start_char is not None and block.end_char is not None
                assert page.text[block.start_char : block.end_char] == block.text


def test_blocks_do_not_overlap_and_stay_inside_the_page(documents):
    for document in documents.values():
        for page in document.pages:
            assert page.blocks[0].start_char == 0
            for previous, current in zip(page.blocks, page.blocks[1:]):
                assert previous.end_char < current.start_char
            for block in page.blocks:
                bbox = block.bbox
                assert bbox is not None
                assert bbox.x + bbox.width <= 1.0
                assert bbox.y + bbox.height <= 1.0


def test_fixture_is_marked_synthetic(manifest, documents):
    assert manifest["synthetic"] is True
    for document in documents.values():
        assert document.metadata["synthetic"] is True


def test_national_id_is_flagged_low_quality(documents):
    national_id = documents["national_id.pdf"]
    assert "OCR_LOW_QUALITY" in national_id.warnings
    assert national_id.quality_score is not None
    assert national_id.quality_score < 0.8


def test_m1_chunks_are_empty_so_case_rag_chunks_pages_itself(documents):
    for document in documents.values():
        assert document.chunks == []


def test_cross_document_facts_are_consistent(documents):
    sale = documents["sale_contract.pdf"].extracted_text
    notice = documents["official_notice.pdf"].extracted_text
    national_id = documents["national_id.pdf"].extracted_text

    for text in (sale, notice):
        assert "1,350,000" in text
        assert "12 مارس" in text
        assert "2025" in text

    assert "29001011234567" in sale
    assert "29001011234567" in national_id
    assert "الوحدة السكنية رقم 12" in sale
    assert "الوحدة السكنية رقم 12" in notice


def test_no_document_exceeds_tier_one_scope(documents):
    # Every fixture is a Tier 1 document; Tier 2 arrives with a different path.
    for document in documents.values():
        assert document.processing_tier.value == 1
        assert document.pages
