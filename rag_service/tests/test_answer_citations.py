from pathlib import Path
from uuid import uuid4

import pytest

from app.answer.citations import (
    case_citation_from_hit,
    legal_citation_from_hit,
    load_source_infos,
    stable_uuid,
)
from app.retrieval.search import CaseHit, LegalHit
from app.shared.enums.statuses import HighlightStatus

PROCESSED = Path(__file__).resolve().parents[1] / "data" / "processed"
pytestmark = pytest.mark.skipif(not PROCESSED.exists(), reason="corpora not built")


def legal_hit(source="civil_code_131_1948", number=147):
    return LegalHit(
        chunk_id=f"{source}:v1.0.0:{number}", legal_source_id=source, article_number=number,
        law_name="x", content="نص المادة", page_number=7, page_end=7, score=0.03,
    )


def case_hit(bbox=True):
    return CaseHit(
        chunk_id="case_001:doc1:c1", organization_id=uuid4(), case_id=uuid4(),
        document_id=uuid4(), version_id=uuid4(), document_type="CONTRACT",
        chunk_type="CLAUSE", content="البند الأول", page_number=2, start_char=10, end_char=40,
        bbox={"x": 0.1, "y": 0.2, "width": 0.5, "height": 0.1} if bbox else None,
        section_title=None, clause_label="البند الأول", score=0.5,
    )


def test_manifests_load_for_all_three_laws():
    infos = load_source_infos(PROCESSED)
    assert set(infos) >= {"civil_code_131_1948", "constitution_2019", "arbitration_law_27_1994"}
    assert infos["civil_code_131_1948"].law_number == "131"
    assert infos["arbitration_law_27_1994"].law_year == 1994


def test_legal_citation_is_complete_and_deterministic():
    infos = load_source_infos(PROCESSED)
    a = legal_citation_from_hit(legal_hit(), infos)
    b = legal_citation_from_hit(legal_hit(), infos)
    assert a.citation_id == b.citation_id
    assert a.article_number == "147" and a.law_year == 1948 and a.official_pdf_page == 7
    assert a.chunk_reference.end_char_offset == len("نص المادة")


def test_different_articles_get_different_ids():
    infos = load_source_infos(PROCESSED)
    assert (legal_citation_from_hit(legal_hit(number=1), infos).citation_id
            != legal_citation_from_hit(legal_hit(number=2), infos).citation_id)


def test_unknown_source_is_refused_not_invented():
    infos = load_source_infos(PROCESSED)
    with pytest.raises(KeyError):
        legal_citation_from_hit(legal_hit(source="no_such_law"), infos)


def test_relevance_is_clamped_into_contract_range():
    infos = load_source_infos(PROCESSED)
    assert legal_citation_from_hit(legal_hit(), infos, relevance_score=7).relevance_score == 1.0


def test_case_citation_keeps_ids_offsets_and_bbox():
    hit = case_hit()
    c = case_citation_from_hit(hit, "عقد بيع")
    assert c.document_id == hit.document_id and c.version_id == hit.version_id
    assert (c.chunk_reference.start_char_offset, c.chunk_reference.end_char_offset) == (10, 40)
    assert c.highlight_status == HighlightStatus.AVAILABLE and c.bbox.width == 0.5


def test_case_citation_without_bbox_has_no_highlight():
    c = case_citation_from_hit(case_hit(bbox=False), "عقد بيع")
    assert c.highlight_status == HighlightStatus.UNAVAILABLE and c.bbox is None


def test_stable_uuid_is_stable():
    assert stable_uuid("a", 1) == stable_uuid("a", 1) != stable_uuid("a", 2)
