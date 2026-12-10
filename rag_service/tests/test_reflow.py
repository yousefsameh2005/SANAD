"""Tests for the PDF line-reflow heuristic."""

from app.ingest.reflow import build_vocabulary, reflow_text


def test_mid_word_split_is_merged():
    vocabulary = build_vocabulary(["لهذه النصوص", "لاحق", "يكون"])
    text = "لهذ\nه النصوص"
    assert reflow_text(text, vocabulary) == "لهذه النصوص"


def test_real_word_boundary_gets_a_space():
    vocabulary = build_vocabulary(["يوجد", "فبمقتضى", "العرف"])
    text = "يوجد\nفبمقتضى العرف"
    assert reflow_text(text, vocabulary) == "يوجد فبمقتضى العرف"


def test_existing_space_is_preserved_as_single_space():
    vocabulary = build_vocabulary(["في", "لفظها"])
    text = "في \nلفظها"
    assert reflow_text(text, vocabulary) == "في لفظها"


def test_blank_lines_become_paragraph_breaks():
    vocabulary = build_vocabulary(["المادة", "نص"])
    text = "المادة\n\nنص"
    assert reflow_text(text, vocabulary) == "المادة\n\nنص"


def test_paragraph_number_is_unmirrored():
    vocabulary = build_vocabulary(["نص"])
    text = "start )2 (\n ، نص"
    assert "(2)" in reflow_text(text, vocabulary)
