"""Split a normalized legal PDF into numbered articles.

Design notes
------------
The Civil Code PDF has three quirks we handle here:

1. **Headings can be split across lines** — `م\nادة 1` — so the regex allows
   whitespace between the letters of "مادة".
2. **Inline references can start a line** — `... فى المادة 864 ، ...` — and look
   like a heading. We reject them with a *sequence check*: an article number
   must be strictly greater than the last accepted one.
3. **Some ranges were repealed** — `المواد من 54 إلى 80 ملغاة` — so gaps are
   expected. We record them instead of treating them as errors.

The splitter never invents text. If a number is missing from the source, it is
simply absent from the output.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from typing import List

from app.ingest.pdf import PdfDocument

# "مادة 1 –", "م\nادة 1 -", "المادة 1", optionally with (1)
HEADING_RE = re.compile(
    r"(?m)^[ \t]*(?:ال)?م\s*ا\s*د\s*ة\s*\(?\s*(\d{1,4})\s*\)?\s*(?:[-–—]\s*)?"
)

# First marker of the actual code body (before it comes the promulgation law).
START_MARKERS = ("باب تمهيدي", "الكتاب الأول", "الكتاب الاول")

# "المواد من 54 إلى 80 ملغاة" with tolerant spacing.
REPEAL_RE = re.compile(
    r"(?:المواد|المادة)\s+من\s+(\d{1,4})\s*إلى\s*(\d{1,4})\s*ملغاة"
)


@dataclass(frozen=True)
class LegalArticle:
    number: int
    text: str
    page_start: int
    page_end: int

    def as_chunk(self) -> str:
        """Text used for embedding: number + body, so the number is searchable."""
        return f"المادة {self.number}: {self.text}"


def text_index(doc: PdfDocument) -> tuple[str, List[int], List[int]]:
    """Return full text plus parallel lists of page start offsets and numbers."""
    parts: List[str] = []
    starts: List[int] = []
    numbers: List[int] = []
    cursor = 0
    for index, page in enumerate(doc.pages):
        if index:
            cursor += 2  # "\n\n"
        starts.append(cursor)
        numbers.append(page.number)
        parts.append(page.text)
        cursor += len(page.text)
    return "\n\n".join(parts), starts, numbers


def page_at(offset: int, starts: List[int], numbers: List[int]) -> int:
    if not starts:
        return 0
    position = bisect_right(starts, offset) - 1
    position = max(0, position)
    return numbers[position]


def find_repealed_ranges(text: str) -> List[tuple[int, int]]:
    """Return (first, last) article ranges explicitly marked as repealed."""
    return [(int(a), int(b)) for a, b in REPEAL_RE.findall(text)]


def split_articles(doc: PdfDocument) -> List[LegalArticle]:
    text, starts, numbers = text_index(doc)

    start_at = 0
    for marker in START_MARKERS:
        index = text.find(marker)
        if index != -1:
            start_at = index
            break

    accepted: List[re.Match] = []
    last_number = 0
    for match in HEADING_RE.finditer(text):
        if match.start() < start_at:
            continue
        number = int(match.group(1))
        # Sequence check: real articles are strictly increasing. This removes
        # inline references such as "المادة 864" that happen to start a line.
        if number <= last_number:
            continue
        accepted.append(match)
        last_number = number

    articles: List[LegalArticle] = []
    for index, match in enumerate(accepted):
        body_start = match.end()
        body_end = accepted[index + 1].start() if index + 1 < len(accepted) else len(text)
        body = text[body_start:body_end].strip()
        if not body:
            continue
        articles.append(
            LegalArticle(
                number=int(match.group(1)),
                text=body,
                page_start=page_at(match.start(), starts, numbers),
                page_end=page_at(max(body_start, body_end - 1), starts, numbers),
            )
        )
    return articles
