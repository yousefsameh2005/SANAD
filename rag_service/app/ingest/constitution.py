"""Constitution-specific ingestion.

The 2019 Constitution PDF differs from the Civil Code in three ways:

1. **Reversed LAM-ALEF ligature** — handled by ``read_pdf_repaired`` and
   :mod:`app.ingest.ligatures`.
2. **Two heading shapes** — ``( مادة1\n)`` / ``مادة(\n2\n)`` early, then
   ``مادة (٥٧)`` and later ``مادة)٠٧١(`` where the brackets are mirrored.
3. **Arabic-Indic digits** — the reader keeps digit runs left-to-right while
   reordering RTL text, so ``٢٣٨`` arrives as ``238``. ``resolve_article_number``
   still accepts the digit-reversed form as a fallback for other extractors.

Page furniture (running header, page number, chapter banners, tatweel rules)
is removed before splitting so article bodies contain legal text only. The
table of contents after the final article is cut off.

Everything above is deterministic and corpus-specific; it never invents text.
"""

from __future__ import annotations

import re
from typing import List, Optional

from app.ingest.articles import LegalArticle, page_at, text_index
from app.ingest.pdf import PdfDocument, PdfPage
from app.ingest.reflow import build_vocabulary, reflow_text

CONSTITUTION_MAX_ARTICLE = 254
# A heading is expected to continue the sequence; a larger jump means a body
# reference such as "مادة 159" was matched, not a real heading.
MAX_ARTICLE_JUMP = 6

# "( مادة1\n)", "مادة(\n2\n)", "مادة (٥٧)", "ما دة(٨٤١)", "مادة)٠٧١("
CONSTITUTION_HEADING_RE = re.compile(
    r"(?m)^[ \t]*\(?[ \t]*م[ \t]*ا[ \t]*د[ \t]*ة[ \t]*[()]?[ \t]*\n?[ \t]*"
    r"([0-9\u0660-\u0669]{1,4})[ \t]*\n?[ \t]*[()]"
)

ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
DIGIT_TRANSLATION = str.maketrans(ARABIC_DIGITS, "0123456789")

TATWEEL_LINE_RE = re.compile(r"^[\s\u0640]+$")
PAGE_NUMBER_RE = re.compile(r"^[ \t]*-[ \t]*\d+[ \t]*-[ \t]*$")
INDEX_LINE_RE = re.compile(r"(?m)^[ \t]*الفهرس[ \t]*$")
DOCUMENT_HEADER = "دستور جمهورية مصر العربية"
OFFICIAL_GAZETTE_MARKERS = ("الجريدة الرسمية", "العدد", "مكرر")
SECTION_PREFIXES = ("الباب", "الفصل", "تمهيد")


def resolve_article_number(raw: str, last: int) -> Optional[int]:
    """Return the article number that continues the sequence, or ``None``.

    The reader reorders each RTL run into logical order and keeps digit runs
    left-to-right, so ``٢٣٨`` arrives as ``238``. The reversed form is still
    accepted as a fallback for text obtained through a different extractor.

    A number must be strictly greater than ``last``, stay within the
    Constitution's article range, and not jump implausibly far (which would
    indicate a body cross-reference instead of a heading).
    """
    digits = raw.translate(DIGIT_TRANSLATION)

    def plausible(value: int) -> bool:
        return (
            last < value <= CONSTITUTION_MAX_ARTICLE
            and value <= last + MAX_ARTICLE_JUMP
        )

    for value in (int(digits), int(digits[::-1])):
        if plausible(value):
            return value
    return None


def _is_furniture(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if TATWEEL_LINE_RE.match(line):
        return True
    if PAGE_NUMBER_RE.match(line):
        return True
    if DOCUMENT_HEADER in stripped:
        return True
    if any(marker in stripped for marker in OFFICIAL_GAZETTE_MARKERS):
        return True
    return False


def _clean_page_lines(text: str) -> List[str]:
    return [line for line in text.split("\n") if not _is_furniture(line)]


def clean_document(doc: PdfDocument) -> PdfDocument:
    """Drop running headers/footers and rules, keeping page boundaries."""
    return PdfDocument(
        path=doc.path,
        pages=[
            PdfPage(number=page.number, text="\n".join(_clean_page_lines(page.text)))
            for page in doc.pages
        ],
    )


def _clean_article_body(text: str) -> str:
    """Remove residual banners that the page pass could not see on their own."""
    kept: List[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            kept.append("")
            continue
        if DOCUMENT_HEADER in stripped or PAGE_NUMBER_RE.match(line):
            continue
        if len(stripped) < 120 and stripped.startswith(SECTION_PREFIXES):
            continue
        kept.append(line)
    cleaned = "\n".join(kept)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def split_constitution_articles(doc: PdfDocument) -> List[LegalArticle]:
    """Split a repaired Constitution PDF into numbered articles."""
    cleaned = clean_document(doc)
    text, starts, numbers = text_index(cleaned)
    vocabulary = build_vocabulary([page.text for page in cleaned.pages])

    accepted: List[tuple[int, int, int]] = []  # (number, start, end)
    last = 0
    for match in CONSTITUTION_HEADING_RE.finditer(text):
        number = resolve_article_number(match.group(1), last)
        if number is None:
            continue
        accepted.append((number, match.start(), match.end()))
        last = number

    # The table of contents follows the last article; it is navigation, not law.
    index_match = INDEX_LINE_RE.search(text)
    text_end = index_match.start() if index_match else len(text)

    articles: List[LegalArticle] = []
    for index, (number, _start, body_start) in enumerate(accepted):
        body_end = accepted[index + 1][1] if index + 1 < len(accepted) else text_end
        body_end = min(body_end, text_end)
        body = text[body_start:body_end]
        body = reflow_text(body, vocabulary)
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
