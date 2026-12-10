"""Tests for Case RAG chunking and mandatory authorization filtering."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple
from uuid import UUID, uuid4

import pytest

from app.ingest.case_chunks import (
    CHUNK_CLAUSE,
    CHUNK_PAGE,
    CHUNK_SECTION,
    MAX_CHUNK_CHARS,
    CaseChunk,
    build_case_chunks,
    filter_authorized_chunks,
)
from app.shared.schemas.auth import RetrievalAuthFilter
from app.shared.schemas.member1 import Member1Output

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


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


def chunks_for(case_key: str) -> Tuple[Dict, List[Member1Output], List[CaseChunk]]:
    manifest, documents = load_case(case_key)
    organization_id = UUID(manifest["organization_id"])
    case_id = UUID(manifest["case_id"])
    chunks: List[CaseChunk] = []
    for document in documents:
        chunks.extend(
            build_case_chunks(
                document, organization_id=organization_id, case_id=case_id
            )
        )
    return manifest, documents, chunks


@pytest.fixture(scope="module")
def case_one():
    return chunks_for("case_001")


@pytest.fixture(scope="module")
def case_two():
    return chunks_for("case_002")


def test_every_chunk_carries_mandatory_metadata(case_one):
    manifest, _, chunks = case_one
    for chunk in chunks:
        assert isinstance(chunk.organization_id, UUID)
        assert isinstance(chunk.case_id, UUID)
        assert isinstance(chunk.document_id, UUID)
        assert isinstance(chunk.version_id, UUID)
        assert str(chunk.organization_id) == manifest["organization_id"]
        assert str(chunk.case_id) == manifest["case_id"]
        assert chunk.document_type
        assert chunk.chunk_type in {CHUNK_CLAUSE, CHUNK_SECTION, CHUNK_PAGE}
        assert chunk.content
        assert chunk.page_number >= 1
        assert chunk.start_char < chunk.end_char


def test_chunk_offsets_slice_exactly_the_page_text(case_one):
    _, documents, chunks = case_one
    pages = {
        (str(document.document_id), page.page_number): page
        for document in documents
        for page in document.pages
    }
    for chunk in chunks:
        page = pages[(str(chunk.document_id), chunk.page_number)]
        assert page.text[chunk.start_char : chunk.end_char] == chunk.content


def test_sale_contract_chunk_types(case_one):
    _, documents, chunks = case_one
    sale = next(d for d in documents if d.document_type.value == "SALE_CONTRACT")
    sale_chunks = [c for c in chunks if c.document_id == sale.document_id]
    counts = {kind: 0 for kind in (CHUNK_CLAUSE, CHUNK_SECTION, CHUNK_PAGE)}
    for chunk in sale_chunks:
        counts[chunk.chunk_type] += 1
    assert counts == {CHUNK_CLAUSE: 7, CHUNK_SECTION: 1, CHUNK_PAGE: 2}


def test_clause_labels_are_captured(case_one):
    _, _, chunks = case_one
    labels = [c.clause_label for c in chunks if c.chunk_type == CHUNK_CLAUSE]
    assert labels == [
        "البند الأول",
        "البند الثاني",
        "البند الثالث",
        "البند الرابع",
        "البند الخامس",
        "البند السادس",
        "البند السابع",
    ]
    fifth = next(c for c in chunks if c.clause_label == "البند الخامس")
    assert "خمسة عشر" in fifth.content
    assert "مفسوخاً" in fifth.content


def test_signature_lines_are_not_glued_to_the_last_clause(case_one):
    _, _, chunks = case_one
    seventh = next(c for c in chunks if c.clause_label == "البند السابع")
    assert "توقيع" not in seventh.content

    signature_chunks = [c for c in chunks if "توقيع البائع" in c.content]
    assert len(signature_chunks) == 1
    assert signature_chunks[0].chunk_type == CHUNK_PAGE


def test_section_title_is_inherited_across_pages(case_one):
    _, documents, chunks = case_one
    sale = next(d for d in documents if d.document_type.value == "SALE_CONTRACT")
    page_two = [
        c
        for c in chunks
        if c.document_id == sale.document_id and c.page_number == 2
    ]
    assert page_two
    assert {c.section_title for c in page_two} == {"عقد بيع ابتدائي"}


def test_national_id_page_stays_one_readable_chunk(case_one):
    _, documents, chunks = case_one
    national_id = next(
        d for d in documents if d.document_type.value == "NATIONAL_ID"
    )
    id_chunks = [c for c in chunks if c.document_id == national_id.document_id]
    assert len(id_chunks) == 1
    assert "الرقم القومي: 29001011234567" in id_chunks[0].content


def test_bbox_stays_on_the_page(case_one):
    for chunk in case_one[2]:
        assert chunk.bbox is not None
        assert 0.0 <= chunk.bbox.x <= 1.0
        assert 0.0 <= chunk.bbox.y <= 1.0
        assert chunk.bbox.x + chunk.bbox.width <= 1.0
        assert chunk.bbox.y + chunk.bbox.height <= 1.0


def test_chunks_respect_the_size_limit(case_one):
    for chunk in case_one[2]:
        assert len(chunk.content) <= MAX_CHUNK_CHARS


def test_chunk_ids_are_unique_and_deterministic(case_one):
    manifest, documents, chunks = case_one
    assert len({c.chunk_id for c in chunks}) == len(chunks)

    organization_id = UUID(manifest["organization_id"])
    case_id = UUID(manifest["case_id"])
    rebuilt = [
        chunk
        for document in documents
        for chunk in build_case_chunks(
            document, organization_id=organization_id, case_id=case_id
        )
    ]
    assert [c.chunk_id for c in rebuilt] == [c.chunk_id for c in chunks]


def test_record_is_json_ready(case_one):
    record = case_one[2][0].to_record()
    assert record["corpus_type"] == "CASE"
    assert isinstance(record["organization_id"], str)
    encoded = json.dumps(record, ensure_ascii=False)
    assert json.loads(encoded) == record


def make_filter(
    manifest: Dict,
    documents: List[Member1Output],
    *,
    authorized_documents=None,
) -> RetrievalAuthFilter:
    version_ids = (
        [d.version_id for d in documents] if authorized_documents is None else []
    )
    document_ids = authorized_documents or []
    return RetrievalAuthFilter(
        organization_id=UUID(manifest["organization_id"]),
        case_id=UUID(manifest["case_id"]),
        authorized_version_ids=version_ids,
        authorized_document_ids=document_ids,
    )


def test_authorized_filter_returns_the_whole_case(case_one):
    manifest, documents, chunks = case_one
    auth = make_filter(manifest, documents)
    allowed = filter_authorized_chunks(chunks, auth)
    assert [c.chunk_id for c in allowed] == [c.chunk_id for c in chunks]


def test_case_id_alone_is_not_authorization(case_one):
    manifest, _, chunks = case_one
    auth = RetrievalAuthFilter(
        organization_id=UUID(manifest["organization_id"]),
        case_id=UUID(manifest["case_id"]),
    )
    with pytest.raises(ValueError, match="case_id alone is not authorization"):
        filter_authorized_chunks(chunks, auth)


def test_same_organization_does_not_leak_another_case(case_one, case_two):
    case_two_manifest, case_two_documents, _ = case_two
    auth = make_filter(case_two_manifest, case_two_documents)
    # Authorization names case_002 versions while asking through case_002, but
    # we feed case_001 chunks: none of them may pass.
    assert filter_authorized_chunks(case_one[2], auth) == []


def test_case_two_filter_returns_only_case_two_chunks(case_one, case_two):
    manifest, documents, case_two_chunks = case_two
    combined = case_one[2] + case_two_chunks
    auth = make_filter(manifest, documents)
    allowed = filter_authorized_chunks(combined, auth)
    assert {c.case_id for c in allowed} == {UUID(manifest["case_id"])}
    assert len(allowed) == len(case_two_chunks)


def test_document_level_authorization_works(case_one):
    manifest, documents, chunks = case_one
    sale = next(d for d in documents if d.document_type.value == "SALE_CONTRACT")
    auth = make_filter(
        manifest, documents, authorized_documents=[sale.document_id]
    )
    allowed = filter_authorized_chunks(chunks, auth)
    assert allowed
    assert {c.document_id for c in allowed} == {sale.document_id}


def test_other_organization_gets_nothing(case_one):
    manifest, _, chunks = case_one
    auth = RetrievalAuthFilter(
        organization_id=uuid4(),
        case_id=UUID(manifest["case_id"]),
        authorized_version_ids=[c.version_id for c in chunks],
    )
    assert filter_authorized_chunks(chunks, auth) == []
