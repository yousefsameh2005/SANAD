"""Check article coverage after Arabic normalization.

Arabic PDFs often store text in presentation forms (U+FE70..U+FEFF). Those look
correct on screen but break regex, search, and embeddings. NFKC normalizes them
to standard Arabic letters.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import pymupdf

ARTICLE_RE = re.compile(r"(?:ال)?م\s*ا\s*د\s*ة\s*\(?\s*([0-9٠-٩]+)")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def article_numbers(path: Path) -> list[int]:
    document = pymupdf.open(path)
    numbers: list[int] = []
    for page in document:
        text = unicodedata.normalize("NFKC", page.get_text("text"))
        for match in ARTICLE_RE.finditer(text):
            numbers.append(int(match.group(1).translate(DIGITS)))
    return numbers


def main() -> None:
    data = Path(r"D:\Graduation Project\Data")
    for path in sorted(data.glob("*.pdf")):
        numbers = article_numbers(path)
        unique = sorted(set(numbers))
        print(path.name)
        print(
            f"  headings={len(numbers)} unique={len(unique)} "
            f"min={unique[0] if unique else None} max={unique[-1] if unique else None}"
        )
        print(f"  first={unique[:8]}")
        print(f"  last={unique[-8:]}")
        print()


if __name__ == "__main__":
    main()
