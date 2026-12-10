"""Analyze article heading detection and gaps in the Civil Code PDF.

Goal: before writing the final splitter, understand:
- how many headings we detect,
- which article numbers are missing,
- what the context around a missing number looks like.
"""

from __future__ import annotations

import re

from app.ingest.pdf import read_pdf

PDF_PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"

# A heading starts a line, may separate the letters of "مادة" with whitespace,
# and is followed by an optional parenthesised number.
HEADING_RE = re.compile(
    r"(?m)^[ \t]*(?:ال)?م\s*ا\s*د\s*ة\s*\(?\s*(\d{1,4})\s*\)?\s*[-–—]?"
)


def main() -> None:
    doc = read_pdf(PDF_PATH)
    text = doc.full_text

    matches = list(HEADING_RE.finditer(text))
    numbers = [int(m.group(1)) for m in matches]
    unique = sorted(set(numbers))

    print(f"pages       : {doc.page_count}")
    print(f"characters  : {len(text):,}")
    print(f"headings    : {len(matches)}")
    print(f"unique nums : {len(unique)}")
    print(f"min / max   : {min(unique)} / {max(unique)}")

    # The real code starts after the introductory "باب تمهيدي" marker.
    start_marker = "باب تمهيدي"
    start_index = text.find(start_marker)
    print(f"\nstart marker '{start_marker}' at char: {start_index}")
    if start_index != -1:
        print("context:", " ".join(text[start_index : start_index + 120].split()))

    # Numbers before the start marker (promulgation law) vs after
    before = [int(m.group(1)) for m in matches if m.start() < start_index]
    after = [int(m.group(1)) for m in matches if m.start() >= start_index]
    print(f"\nheadings before start: {before}")
    print(f"headings after start : {len(after)} unique {len(set(after))}")

    expected = 1148  # Egyptian Civil Code, Law 131/1948
    unique_after = sorted(set(after))
    missing = [n for n in range(1, expected + 1) if n not in set(unique_after)]
    print(f"\nmissing in 1..{expected}: {len(missing)}")
    print(f"missing (first 60)       : {missing[:60]}")

    # Show context around the first 5 gaps to see why they were missed.
    print("\n=== CONTEXT FOR FIRST GAPS ===")
    present_positions = {
        int(m.group(1)): m.start() for m in matches if m.start() >= start_index
    }
    for gap in missing[:5]:
        # find nearest heading after the gap
        next_numbers = [n for n in unique_after if n > gap]
        if not next_numbers:
            continue
        next_no = next_numbers[0]
        pos = present_positions.get(next_no)
        if pos is None:
            continue
        context = text[max(0, pos - 220) : pos + 80]
        print(f"\n--- gap {gap}, showing text before heading {next_no} ---")
        print(" ".join(context.split()))


if __name__ == "__main__":
    main()
