"""Find duplicate article-heading numbers after the start marker.

Duplicates usually mean a false positive (an inline reference that happened to
start a line) or the introductory promulgation articles.
"""

from __future__ import annotations

import re
from collections import Counter

from app.ingest.pdf import read_pdf

PDF_PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"

HEADING_RE = re.compile(
    r"(?m)^[ \t]*(?:ال)?م\s*ا\s*د\s*ة\s*\(?\s*(\d{1,4})\s*\)?\s*[-–—]?"
)


def main() -> None:
    doc = read_pdf(PDF_PATH)
    text = doc.full_text
    start = text.find("باب تمهيدي")

    matches = [m for m in HEADING_RE.finditer(text) if m.start() >= start]
    numbers = [int(m.group(1)) for m in matches]
    counts = Counter(numbers)
    duplicates = {n: c for n, c in counts.items() if c > 1}
    print(f"headings after start: {len(matches)}")
    print(f"duplicates: {duplicates}")

    for number in duplicates:
        print(f"\n=== article {number}: all occurrences ===")
        for match in matches:
            if int(match.group(1)) != number:
                continue
            ctx_start = max(0, match.start() - 120)
            ctx_end = min(len(text), match.end() + 120)
            print(f"  at {match.start()}:")
            print("    " + " ".join(text[ctx_start:ctx_end].split()))


if __name__ == "__main__":
    main()
