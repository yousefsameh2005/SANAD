"""Repair the reversed LAM-ALEF ligature in some Arabic PDFs.

Problem
-------
Some Arabic PDFs embed the mandatory LAM-ALEF ligature (``لا``) as a single
glyph whose ToUnicode entry contains both letters in *visual* order. PyMuPDF's
plain text extraction then returns the two letters reversed:

    الأمانة  ->  األمانة
    الإسلام  ->  اإلسالم
    الاستفتاء ->  االستفتاء

The 2019 Egyptian Constitution PDF in ``Data/`` has exactly this defect.

Signal
------
``page.get_texttrace()`` exposes every character's glyph id. The second letter
of a broken ligature is *synthetic*: PyMuPDF reports glyph id ``-1`` for it,
and it is emitted immediately before the following LAM. Swapping that
alef-family character with the following LAM restores the word.

A lower-level helper also accepts ``rawdict`` characters, where the synthetic
half is marked by a zero-width bbox instead of a ``-1`` glyph id.

This is verified against the Constitution PDF: 1,418 occurrences were followed
by LAM, and the repair turns `األمانة` / `اإلسالم` / `االستفتاء` / `اآلثار` back
into their correct forms.

The rule is corpus-specific and must only be applied to PDFs known to have
this encoding defect. It never touches genuine ``أ`` / ``إ`` / ``آ`` letters
because those have a real glyph id and width.
"""

from __future__ import annotations

from typing import Iterable, List, Sequence, Tuple

ALEF_FAMILY = frozenset("اأإآ")
LAM = "ل"
ZERO_WIDTH_EPSILON = 0.01


def is_zero_width(width: float) -> bool:
    """A synthetic ligature component has (almost) no horizontal extent."""
    return abs(width) < ZERO_WIDTH_EPSILON


def repair_ligature_pairs(pairs: Iterable[Tuple[str, float]]) -> str:
    """Rebuild text from ``(character, width)`` pairs, fixing the ligature.

    A zero-width alef-family character followed by a LAM means the PDF stored
    ``LAM + ALEF`` as ``ALEF + LAM``; swap them back.
    """
    items: List[Tuple[str, float]] = list(pairs)
    output: List[str] = []
    index = 0
    while index < len(items):
        character, width = items[index]
        if (
            is_zero_width(width)
            and character in ALEF_FAMILY
            and index + 1 < len(items)
            and items[index + 1][0] == LAM
        ):
            output.append(LAM)
            output.append(character)
            index += 2
            continue
        output.append(character)
        index += 1
    return "".join(output)


def repair_ligature_chars(chars: Sequence[dict]) -> str:
    """Apply :func:`repair_ligature_pairs` to PyMuPDF ``rawdict`` characters."""
    pairs = (
        (char["c"], float(char["bbox"][2]) - float(char["bbox"][0]))
        for char in chars
    )
    return repair_ligature_pairs(pairs)


def repair_ligature_trace(chars: Sequence[Sequence]) -> str:
    """Repair a ``get_texttrace`` character run already in logical order.

    Each trace character is ``(unicode, glyph_id, origin_x, origin_y, bbox)``.
    The synthetic half of the broken ligature carries glyph id ``-1`` and sits
    immediately before the LAM; swapping restores ``LAM + ALEF``.

    Callers must reverse RTL runs *before* calling this function.
    """
    output: List[str] = []
    index = 0
    count = len(chars)
    while index < count:
        codepoint = int(chars[index][0])
        glyph = int(chars[index][1])
        character = chr(codepoint)
        if (
            glyph == -1
            and character in ALEF_FAMILY
            and index + 1 < count
            and chr(int(chars[index + 1][0])) == LAM
        ):
            output.append(LAM)
            output.append(character)
            index += 2
            continue
        output.append(character)
        index += 1
    return "".join(output)
