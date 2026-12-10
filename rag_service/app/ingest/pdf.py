"""PDF reading for legal ingestion.

Keeps page numbers (1-based) because citations must point back to the source
page. Applies the corpus-specific Arabic normalization from `arabic.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Union

import pymupdf

from app.ingest.arabic import normalize_arabic
from app.ingest.ligatures import repair_ligature_trace


@dataclass(frozen=True)
class PdfPage:
    number: int          # 1-based page number in the PDF
    text: str            # normalized text


@dataclass(frozen=True)
class PdfDocument:
    path: Path
    pages: List[PdfPage]

    @property
    def full_text(self) -> str:
        """All pages joined with a blank line between them."""
        return "\n\n".join(page.text for page in self.pages if page.text)

    @property
    def page_count(self) -> int:
        return len(self.pages)


def read_pdf(path: Union[str, Path], *, fix_kaf: bool = True) -> PdfDocument:
    """Read a PDF and return normalized pages.

    Args:
        path: PDF file path.
        fix_kaf: apply the broken-KAF repair used by the Civil Code PDF.
            Keep this True for the current legal corpus; set False for other
            PDFs whose fonts are known to be correct.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")

    document = pymupdf.open(path)
    pages: List[PdfPage] = []
    for index, page in enumerate(document, start=1):
        raw = page.get_text("text")
        text = normalize_arabic(raw, fix_kaf=fix_kaf)
        pages.append(PdfPage(number=index, text=text))

    return PdfDocument(path=path, pages=pages)


def _is_digit(character: str) -> bool:
    """ASCII, Arabic-Indic, or extended Arabic-Indic digit."""
    code = ord(character)
    return (
        0x30 <= code <= 0x39
        or 0x0660 <= code <= 0x0669
        or 0x06F0 <= code <= 0x06F9
    )


def _logical_rtl_chars(chars: List[Sequence]) -> List[Sequence]:
    """Reorder one RTL run into logical order, keeping digit runs LTR.

    Arabic letters are stored left-to-right but read right-to-left, so the run
    is reversed. Digits are the opposite: they are read left-to-right, so each
    maximal digit run is flipped back after the global reversal. Without this,
    ``٢٣٧`` becomes ``٧٣٢``.
    """
    ordered = list(reversed(chars))
    index = 0
    while index < len(ordered):
        if _is_digit(chr(int(ordered[index][0]))):
            end = index
            while end < len(ordered) and _is_digit(chr(int(ordered[end][0]))):
                end += 1
            ordered[index:end] = reversed(ordered[index:end])
            index = end
        else:
            index += 1
    return ordered


def read_pdf_repaired(
    path: Union[str, Path],
    *,
    repair_lam_alef: bool = True,
    fix_kaf: bool = False,
) -> PdfDocument:
    """Read a PDF through ``get_texttrace`` and repair the reversed LAM-ALEF ligature.

    Some legal PDFs (the 2019 Constitution) encode ``لا`` as one glyph whose
    letters come out in swapped order. Plain ``get_text`` cannot detect this.
    ``get_texttrace`` exposes the glyph id: the synthetic half of the ligature
    carries glyph id ``-1``, which is the signal
    :mod:`app.ingest.ligatures` uses.

    Trace reconstruction is used instead of ``rawdict`` because ``rawdict``
    splits a visual line at every font-run change (e.g. before a final ``ى``),
    which inserts false spaces inside words.

    Args:
        path: PDF file path.
        repair_lam_alef: apply the corpus-specific ligature repair.
        fix_kaf: apply the Civil Code broken-KAF repair (default False; the
            Constitution PDF has correct KAF glyphs).
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")

    document = pymupdf.open(path)
    pages: List[PdfPage] = []
    for index, page in enumerate(document, start=1):
        pieces: List[str] = []
        previous_y: float | None = None
        for span in page.get_texttrace():
            chars = list(span["chars"])
            if span.get("bidi_lvl", 0) % 2 == 1:
                chars = _logical_rtl_chars(chars)
            if repair_lam_alef:
                piece = repair_ligature_trace(chars)
            else:
                piece = "".join(chr(int(char[0])) for char in chars)
            y = float(span["bbox"][1])
            if previous_y is not None and abs(y - previous_y) > 3:
                pieces.append("\n")
            previous_y = y
            pieces.append(piece)
        text = normalize_arabic("".join(pieces), fix_kaf=fix_kaf)
        pages.append(PdfPage(number=index, text=text))

    return PdfDocument(path=path, pages=pages)
