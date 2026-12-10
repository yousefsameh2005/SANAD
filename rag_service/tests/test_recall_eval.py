"""Tests for recall/MRR accounting and fixture scope loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.eval.recall import (
    EvaluationReport,
    QuestionOutcome,
    load_case_scope,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"


def outcome(
    question_id: str,
    track: str,
    legal_rank=None,
    case_rank=None,
    clause_rank=None,
):
    return QuestionOutcome(
        question_id=question_id,
        track=track,
        mode="hybrid",
        legal_rank=legal_rank,
        case_rank=case_rank,
        clause_rank=clause_rank,
    )


def test_legal_hit_and_rank():
    item = outcome("L01", "LEGAL", legal_rank=3)

    assert not item.hit(1)
    assert not item.hit(2)
    assert item.hit(3)
    assert item.rank() == 3


def test_case_hit_uses_the_case_rank_only():
    item = outcome("C01", "CASE", legal_rank=1, case_rank=4)

    assert item.legal_hit(1)
    assert not item.hit(3)
    assert item.hit(4)
    assert item.rank() == 4


def test_hybrid_needs_both_tracks_and_uses_the_worse_rank():
    item = outcome("H01", "HYBRID", legal_rank=1, case_rank=4)

    assert not item.hit(3)
    assert item.hit(4)
    assert item.rank() == 4

    missing_case = outcome("H02", "HYBRID", legal_rank=1, case_rank=None)
    assert not missing_case.hit(10)
    assert missing_case.rank() is None


def test_summary_computes_recall_and_mrr_per_track():
    report = EvaluationReport(
        modes=("hybrid",),
        k_values=(1, 3),
        outcomes=[
            outcome("L01", "LEGAL", legal_rank=1),
            outcome("L02", "LEGAL", legal_rank=3),
            outcome("C01", "CASE", case_rank=2),
            outcome("H01", "HYBRID", legal_rank=1, case_rank=2),
        ],
        abstentions_excluded=2,
    )

    rows = {row["track"]: row for row in report.summary()}

    assert rows["LEGAL"]["count"] == 2
    assert rows["LEGAL"]["recall"][1] == 0.5
    assert rows["LEGAL"]["recall"][3] == 1.0
    assert rows["LEGAL"]["mrr"] == pytest.approx((1.0 + 1 / 3) / 2)

    assert rows["CASE"]["recall"][1] == 0.0
    assert rows["CASE"]["recall"][3] == 1.0

    assert rows["HYBRID"]["recall"][1] == 0.0
    assert rows["HYBRID"]["recall"][3] == 1.0
    assert rows["HYBRID"]["mrr"] == pytest.approx(1 / 2)


def test_summary_omits_tracks_without_questions():
    report = EvaluationReport(
        modes=("hybrid",),
        k_values=(1,),
        outcomes=[outcome("L01", "LEGAL", legal_rank=1)],
        abstentions_excluded=1,
    )

    rows = report.summary()

    assert [row["track"] for row in rows] == ["LEGAL"]


def test_case_scope_maps_document_ids_to_fixture_filenames():
    scope = load_case_scope(FIXTURES, "case_001")

    assert scope.auth.case_id is not None
    assert scope.auth.organization_id is not None
    assert len(scope.auth.authorized_version_ids) == 4
    assert set(scope.documents.values()) == {
        "sale_contract.pdf",
        "official_notice.pdf",
        "power_of_attorney.pdf",
        "national_id.pdf",
    }
