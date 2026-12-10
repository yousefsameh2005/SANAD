"""Arbitration Law No. 27 of 1994 ingestion.

The PDF differs from the Civil Code and the Constitution in several ways:

1. **Presentation forms** — the text layer stores Arabic presentation forms
   (``ﻣﺎدة``), but in correct logical order. NFKC in
   :func:`app.ingest.arabic.normalize_arabic` folds them back to plain letters.
2. **Broken KAF glyph** — like the Civil Code PDF, some KAF glyphs are mapped
   to ALEF WITH MADDA (``آان`` for ``كان``), so ``fix_kaf=True`` is required.
3. **Digit order is visual** — every multi-digit run in an Arabic line is
   stored reversed, so ``مادة (21)`` is article 12, ``مادة (01)`` is article 10,
   and ``قانون رقم 72 لسنة 4991`` is law 27 of 1994. Digit runs inside Arabic
   lines are flipped back; heading numbers are additionally resolved against
   the expected sequence
   (:func:`app.ingest.numbering.resolve_sequence_number`).
4. **Split heading words** — one heading is stored as ``ما (31) دة`` where the
   number sits *inside* the word ``مادة``.
5. **Mirrored brackets** — ``مادة\n55 )\n(`` and ``مادة 4) (`` both occur.

Page furniture (the running ``قانون`` header, page numbers, the document
title) is dropped, and the PDF is cut at the amendment-law preamble that
follows article 58. The reader never invents text: an article is emitted only
when its heading appears in the source and continues the sequence.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Union

import pymupdf

from app.ingest.arabic import normalize_arabic
from app.ingest.articles import LegalArticle, page_at, text_index
from app.ingest.numbering import resolve_sequence_number
from app.ingest.pdf import PdfDocument, PdfPage
from app.ingest.reflow import build_vocabulary, reflow_text

ARBITRATION_MAX_ARTICLE = 58
# A heading continues the sequence; a bigger jump means the regex matched a
# body cross-reference such as "المادة 25" rather than a real heading.
MAX_ARTICLE_JUMP = 4

# "مادة\n(1)", "مادة\n( 13 )", "مادة\n4) (", "مادة\n55 )\n(", "مادة\n91:"
ARBITRATION_HEADING_RE = re.compile(
    r"(?m)^[ \t]*(?:\d{1,3}[ \t]*[()][ \t]*)?"
    r"م[\s]*ا[\s]*د[\s]*ة[\s]*(?:\d{1,3}[ \t]*[()][ \t]*)?[()]?[\s]*(\d{1,4})[\s]*[()]?"
)
# "ما\nدة ) 31 (" — the number is stored between "ما" and "دة".
SPLIT_HEADING_RE = re.compile(
    r"(?m)^[ \t]*(?:\d{1,3}[ \t]*)?"
    r"م[\s]*ا[\s]*[()]?[\s]*(\d{1,4})[\s]*[()]?[\s]*د[\s]*ة"
)

PAGE_NUMBER_RE = re.compile(r"^[ \t|]*\d{1,3}[ \t|]*$")
RUNNING_HEADER_RE = re.compile(r"^[ \t]*قانون[ \t]*$")
# The source prints Arabic-context numbers with Arabic-Indic digits, always in
# visual order. Latin-context numbers (phone numbers, URLs) use ASCII digits and
# are already in reading order, so flipping only Arabic-Indic runs is exact.
ARABIC_INDIC_RUN_RE = re.compile(r"[\u0660-\u0669]+")
TITLE_MARKER = "في شأن التحكيم في المواد المدنية والتجارية"
# The amendment laws follow the last article; they are separate instruments.
DOCUMENT_END_MARKER = "بتعديل بعض أحكام قانون التحكيم"
SECTION_PREFIXES = ("الباب", "الفصل", "القسم")


def _flip_arabic_digit_runs(raw: str) -> str:
    """Put visual-order Arabic-Indic digit runs back into logical order.

    The PDF stores ``١٩٩٤`` as ``٤٩٩١``. Single digits are their own reverse, so
    only longer runs are touched.
    """
    return ARABIC_INDIC_RUN_RE.sub(
        lambda match: match.group(0)[::-1] if len(match.group(0)) > 1 else match.group(0),
        raw,
    )


def read_arbitration_pdf(path: Union[str, Path]) -> PdfDocument:
    """Read the Arbitration PDF line by line from the structured text layer.

    ``get_text('dict')`` is used instead of ``get_text('text')`` because the
    latter emits the line's spans in visual order, which turns every line into
    reversed words. The ``dict`` spans are already in logical order.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")

    document = pymupdf.open(path)
    pages: List[PdfPage] = []
    for index, page in enumerate(document, start=1):
        lines: List[str] = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                text = "".join(span["text"] for span in line["spans"])
                text = normalize_arabic(_flip_arabic_digit_runs(text), fix_kaf=True)
                if text.strip():
                    lines.append(text)
        pages.append(PdfPage(number=index, text="\n".join(lines)))
    return PdfDocument(path=path, pages=pages)


def _is_furniture(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if RUNNING_HEADER_RE.match(line):
        return True
    if TITLE_MARKER in stripped:
        return True
    return False


def clean_document(doc: PdfDocument) -> PdfDocument:
    """Drop running headers/titles and page numbers, keeping page boundaries."""
    pages: List[PdfPage] = []
    for page in doc.pages:
        lines = [line for line in page.text.split("\n") if not _is_furniture(line)]
        # The page number is the first or last non-empty line on the page.
        while lines and PAGE_NUMBER_RE.match(lines[0]):
            lines.pop(0)
        while lines and PAGE_NUMBER_RE.match(lines[-1]):
            lines.pop()
        pages.append(PdfPage(number=page.number, text="\n".join(lines)))
    return PdfDocument(path=doc.path, pages=pages)


def _find_headings(text: str) -> List[tuple[int, int, str]]:
    """Return ``(start, end, raw_digits)`` for every heading-shaped line."""
    matches: List[tuple[int, int, str]] = []
    seen_starts = set()
    for pattern in (ARBITRATION_HEADING_RE, SPLIT_HEADING_RE):
        for match in pattern.finditer(text):
            if match.start() in seen_starts:
                continue
            seen_starts.add(match.start())
            matches.append((match.start(), match.end(), match.group(1)))
    return sorted(matches)


def _clean_article_body(text: str) -> str:
    kept: List[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            kept.append("")
            continue
        if _is_furniture(line) or PAGE_NUMBER_RE.match(line):
            continue
        if len(stripped) < 120 and stripped.startswith(SECTION_PREFIXES):
            continue
        kept.append(line)
    cleaned = "\n".join(kept)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()

    # Mirrored heading brackets can leave a lone "(" at the start of the body
    # (article 55 is printed as "مادة\\n55 )\\n(" ). Keep real list markers
    # such as "(أ)".
    if cleaned.startswith("(") and not re.match(r"^\(\s*[أ-ي]\s*\)", cleaned):
        cleaned = cleaned[1:].lstrip()
    return cleaned


def split_arbitration_articles(doc: PdfDocument) -> List[LegalArticle]:
    """Split the Arbitration Law PDF into its 58 numbered articles."""
    cleaned = clean_document(doc)
    text, starts, numbers = text_index(cleaned)

    # Everything from the amendment-law preamble onward belongs to other laws.
    end = text.rfind(DOCUMENT_END_MARKER)
    if end != -1:
        text = text[:end]

    vocabulary = build_vocabulary([page.text for page in cleaned.pages])

    accepted: List[tuple[int, int, int]] = []  # (number, start, body_start)
    last = 0
    for start, body_start, raw_digits in _find_headings(text):
        number = resolve_sequence_number(
            raw_digits,
            last,
            max_value=ARBITRATION_MAX_ARTICLE,
            max_jump=MAX_ARTICLE_JUMP,
        )
        if number is None:
            continue
        accepted.append((number, start, body_start))
        last = number

    articles: List[LegalArticle] = []
    for index, (number, _start, body_start) in enumerate(accepted):
        body_end = accepted[index + 1][1] if index + 1 < len(accepted) else len(text)
        body = reflow_text(text[body_start:body_end], vocabulary)
        body = _clean_article_body(body)
        if not body:
            continue
        articles.append(
            LegalArticle(
                number=number,
                text=body,
                page_start=page_at(body_start, starts, numbers),
                page_end=page_at(max(body_start, body_end - 1), starts, numbers),
            )
        )
    return articles
