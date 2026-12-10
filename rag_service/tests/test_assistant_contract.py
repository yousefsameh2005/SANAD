"""AnswerPart / AssistantResponse contract rules (MD §7.2, §7.5, F-05, F-06)."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.shared.enums.statuses import (
    AbstentionCode,
    AnswerPartStatus,
    AnswerSegmentKind,
    AnswerStatus,
    RagType,
    RouterOutcome,
)
from app.shared.schemas.assistant import (
    AnswerPart,
    AnswerSegment,
    AssistantResponse,
    RoutingMetadata,
)
from app.shared.schemas.citations import CitationResolution, LegalCitation
from app.shared.schemas.documents import DocumentChunkReference


def legal_citation() -> LegalCitation:
    return LegalCitation(
        citation_id=uuid4(),
        source_id=uuid4(),
        law_name="القانون المدني",
        law_number="131",
        law_year=1948,
        article_number="147",
        corpus_version="1.0.0",
        quoted_text="العقد شريعة المتعاقدين",
        source_reference="civil_code_131_1948#147",
        chunk_reference=DocumentChunkReference(
            chunk_id=uuid4(), version_id=uuid4(), document_id=uuid4(),
            page_number=1, start_char_offset=0, end_char_offset=10,
        ),
        relevance_score=0.9,
    )


def gen(text="شرح"):
    return AnswerSegment(kind=AnswerSegmentKind.GENERATED, text=text)


def quoted(index=0):
    return AnswerSegment(kind=AnswerSegmentKind.QUOTED, text="نص", citation_index=index)


def answered_part(**kw):
    data = dict(
        source_scope=RagType.LEGAL, answer="إجابة", status=AnswerPartStatus.ANSWERED,
        segments=[gen(), quoted()],
        citations=CitationResolution(legal_citations=[legal_citation()]),
    )
    data.update(kw)
    return AnswerPart(**data)


def abstained_part(code=AbstentionCode.NO_LEGAL_SOURCE, **kw):
    data = dict(
        source_scope=RagType.LEGAL, answer="لا يوجد", status=AnswerPartStatus.ABSTAINED,
        segments=[gen("لا يوجد")], abstention_code=code, abstention_reason="no source",
    )
    data.update(kw)
    return AnswerPart(**data)


def routing():
    return RoutingMetadata(
        outcome=RouterOutcome.LEGAL, confidence=0.9, reasoning="legal keywords",
        selected_rags=[RagType.LEGAL],
    )


def response(parts, status, **kw):
    return AssistantResponse(
        conversation_id=uuid4(), message_id=uuid4(), answer="ن", status=status,
        answer_parts=parts, routing_metadata=routing(), **kw,
    )


def test_valid_answered_part():
    assert answered_part().status == AnswerPartStatus.ANSWERED


def test_part_requires_segments():
    with pytest.raises(ValidationError):
        answered_part(segments=[])


def test_answered_requires_citation():
    with pytest.raises(ValidationError):
        answered_part(citations=CitationResolution())


def test_answered_requires_generated_segment():
    with pytest.raises(ValidationError):
        answered_part(segments=[quoted()])


def test_quoted_requires_valid_citation_index():
    with pytest.raises(ValidationError):
        answered_part(segments=[gen(), quoted(index=5)])
    with pytest.raises(ValidationError):
        answered_part(segments=[gen(), AnswerSegment(kind=AnswerSegmentKind.QUOTED, text="x")])


def test_abstained_requires_code_and_reason():
    assert abstained_part().abstention_code == AbstentionCode.NO_LEGAL_SOURCE
    with pytest.raises(ValidationError):
        abstained_part(abstention_code=None)
    with pytest.raises(ValidationError):
        abstained_part(abstention_reason=None)


def test_partial_track_failure_not_on_answered_part():
    with pytest.raises(ValidationError):
        answered_part(abstention_code=AbstentionCode.PARTIAL_TRACK_FAILURE)


def test_partial_response_ok_with_partial_track_failure():
    parts = [answered_part(), abstained_part(AbstentionCode.PARTIAL_TRACK_FAILURE,
                                              source_scope=RagType.CASE)]
    assert response(parts, AnswerStatus.PARTIAL).status == AnswerStatus.PARTIAL


def test_partial_track_failure_rejected_outside_partial_response():
    parts = [abstained_part(AbstentionCode.PARTIAL_TRACK_FAILURE)]
    with pytest.raises(ValidationError):
        response(parts, AnswerStatus.ABSTAINED, abstention_code=AbstentionCode.NO_LEGAL_SOURCE,
                 abstention_reason="x")


def test_abstained_response_requires_code():
    with pytest.raises(ValidationError):
        response([abstained_part()], AnswerStatus.ABSTAINED, abstention_reason="x")
    ok = response([abstained_part()], AnswerStatus.ABSTAINED,
                  abstention_code=AbstentionCode.NO_LEGAL_SOURCE, abstention_reason="x")
    assert ok.abstention_code == AbstentionCode.NO_LEGAL_SOURCE


def test_abstained_response_cannot_contain_answered_part():
    with pytest.raises(ValidationError):
        response([answered_part()], AnswerStatus.ABSTAINED,
                 abstention_code=AbstentionCode.NO_LEGAL_SOURCE, abstention_reason="x")
