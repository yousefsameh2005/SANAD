"""Unit tests for Arabic text normalization and KAF repair."""

import pytest

from app.ingest.arabic import (
    BROKEN_KAF,
    fix_broken_kaf,
    normalize_arabic,
)


def test_broken_kaf_is_repaired():
    # In the broken PDF: المحاآم -> المحاكم, آان -> كان
    broken = f"المحا{BROKEN_KAF}م {BROKEN_KAF}ان"
    fixed = fix_broken_kaf(broken)
    assert fixed == "المحاكم كان"


def test_genuine_madda_preserved_via_presentation_form():
    # Genuine madda in the PDF comes through U+FE81 / U+FE82 (isolated/final)
    # or U+FEF5 (LAM + ALEF WITH MADDA ligature)
    sample = "ا\uFEF5ﺗﻴﺔ \uFE81ﺛﺎر \uFE81ﺧﺮ"  # الآتية آثار آخر
    normalized = normalize_arabic(sample, fix_kaf=True)
    assert "الآتية" in normalized
    assert "آثار" in normalized
    assert "آخر" in normalized


def test_digits_normalized_to_ascii():
    sample = "المادة ١٤٩ لسنة ١٩٤٨"
    normalized = normalize_arabic(sample, fix_kaf=False)
    assert "149" in normalized
    assert "1948" in normalized


def test_tatweel_and_tashkeel_removed():
    sample = "الـقـانـُونُ الـمَـدَنِـيُّ"
    normalized = normalize_arabic(sample, fix_kaf=False)
    assert normalized == "القانون المدني"


def test_whitespace_and_newlines_cleaned():
    sample = "مادة 1  \t  –\n\n\n\nتسري   النصوص"
    normalized = normalize_arabic(sample, fix_kaf=False)
    assert normalized == "مادة 1 –\n\nتسري النصوص"
