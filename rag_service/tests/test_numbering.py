"""Tests for the shared sequence-number resolver."""

from __future__ import annotations

from app.ingest.numbering import resolve_sequence_number


def test_accepts_the_next_number():
    assert resolve_sequence_number("3", last=2, max_value=58) == 3


def test_accepts_a_small_jump():
    assert resolve_sequence_number("5", last=3, max_value=58) == 5


def test_rejects_a_body_cross_reference():
    # "المادة 58" inside article 12 must not look like a heading.
    assert resolve_sequence_number("58", last=12, max_value=58) is None


def test_rejects_numbers_below_the_sequence():
    assert resolve_sequence_number("2", last=10, max_value=58) is None


def test_accepts_the_visual_order_digit_reversal():
    # The source prints article 12 as "(21)".
    assert resolve_sequence_number("21", last=11, max_value=58) == 12
    assert resolve_sequence_number("01", last=9, max_value=58) == 10
    assert resolve_sequence_number("41", last=13, max_value=58) == 14


def test_prefers_the_logical_reading_when_both_fit():
    # 15 is plausible on its own, so it is not treated as reversed 51.
    assert resolve_sequence_number("15", last=14, max_value=58) == 15


def test_rejects_values_beyond_the_statute():
    assert resolve_sequence_number("59", last=58, max_value=58) is None


def test_ignores_non_digits():
    assert resolve_sequence_number("", last=0, max_value=58) is None
