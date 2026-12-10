"""Inspect a legal PDF before ingesting it.

Usage:
    python scripts/inspect_legal_pdf.py "D:\Graduation Project\Data\القانون المدني.pdf"

It answers four questions:
1. How many pages?
2. Is there a real text layer, or is it a scanned image?
3. How many article headings can we detect?
4. What does the text actually look like?
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pymupdf

ARTICLE_RE = re.compile(r"(?:المادة|مادة)\s*[\(\[]?\s*([0-9٠-٩]+)\s*[\)\]]?")


def normalize_digits(value: str) -> str:
    return value.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))


def inspect(path: Path) -> None:
    document = pymupdf.open(path)
    pages = [page.get_text("text") for page in document]
    total_chars = sum(len(text) for text in pages)
    empty_pages = [index + 1 for index, text in enumerate(pages) if len(text.strip()) < 50]
    articles = []

    for page_number, text in enumerate(pages, start=1):
        for match in ARTICLE_RE.finditer(text):
            articles.append((normalize_digits(match.group(1)), page_number))

    print(f"FILE      : {path.name}")
    print(f"PAGES     : {len(pages)}")
    print(f"CHARS     : {total_chars:,}")
    print(f"AVG/PAGE  : {total_chars // max(len(pages), 1):,}")
    print(f"EMPTY<50  : {len(empty_pages)} pages {empty_pages[:10]}")
    print(f"ARTICLES  : {len(articles)} headings, unique numbers {len({a[0] for a in articles})}")
    if articles:
        print(f"FIRST     : {articles[:5]}")
        print(f"LAST      : {articles[-5:]}")
    print("SAMPLE    :")
    sample = pages[0].strip().replace("\n", " ")[:300] if pages else ""
    print(f"  {sample}")
    print("-" * 80)


def main() -> None:
    if len(sys.argv) < 2:
        print("usage: python scripts/inspect_legal_pdf.py <pdf> [<pdf> ...]")
        raise SystemExit(1)

    for raw in sys.argv[1:]:
        inspect(Path(raw))


if __name__ == "__main__":
    main()
