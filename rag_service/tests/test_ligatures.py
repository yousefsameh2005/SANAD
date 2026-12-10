"""Tests for the reversed LAM-ALEF ligature repair.

The 2019 Constitution PDF stores ``لا`` as one glyph whose two letters come out
in visual order. These tests pin the repair at the character layer so the
parser never depends on the PDF being present.
"""

from __future__ import annotations

from app.ingest.ligatures import (
    repair_ligature_pairs,
    repair_ligature_trace,
)
from app.ingest.pdf import _logical_rtl_chars


def test_zero_width_alef_before_lam_is_swapped():
    pairs = [("ا", 8.0), ("أ", 0.0), ("ل", 7.0), ("م", 7.0)]

    assert repair_ligature_pairs(pairs) == "الأم"


def test_real_alef_with_a_glyph_box_is_untouched():
    # A genuine hamza-alef has width; only the synthetic half is zero-width.
    pairs = [("ا", 8.0), ("أ", 7.0), ("ل", 7.0), ("م", 7.0)]

    assert repair_ligature_pairs(pairs) == "األم"


def test_zero_width_character_not_followed_by_lam_is_untouched():
    pairs = [("ا", 8.0), ("أ", 0.0), ("م", 7.0)]

    assert repair_ligature_pairs(pairs) == "اأم"


def test_trace_repair_uses_glyph_id_minus_one():
    chars = [
        (0x0627, 910),  # ا
        (0x0623, -1),   # synthetic أ
        (0x0644, 720),  # ل
        (0x0645, 995),  # م
    ]

    assert repair_ligature_trace(chars) == "الأم"


def test_trace_repair_ignores_real_hamza():
    chars = [
        (0x0627, 910),
        (0x0623, 911),  # real glyph, not synthetic
        (0x0644, 720),
    ]

    assert repair_ligature_trace(chars) == "األ"


def test_rtl_reordering_keeps_digit_runs_left_to_right():
    # Stored visual order: ٢ ٣ ٧; reversing the run and then flipping the digit
    # run must restore ٢٣٧.
    chars = [
        (ord("٢"), 763),
        (ord("٣"), 764),
        (ord("٧"), 768),
    ]

    ordered = _logical_rtl_chars(chars)
    text = "".join(chr(int(char[0])) for char in ordered)

    assert text == "٢٣٧"


def test_rtl_reordering_flips_letters():
    # Stored visual order: ة د ا م -> م ا د ة.
    chars = [
        (ord("ة"), 915),
        (ord("د"), 937),
        (ord("ا"), 910),
        (ord("م"), 995),
    ]

    ordered = _logical_rtl_chars(chars)
    text = "".join(chr(int(char[0])) for char in ordered)

    assert text == "مادة"
