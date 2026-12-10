"""Inspect the exact line structure around a mid-word split (لهذ / ه).

Raw text uses Arabic presentation forms, so we normalize each page first.
"""

from __future__ import annotations

import unicodedata

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def main() -> None:
    doc = pymupdf.open(PATH)
    for page_index, page in enumerate(doc):
        raw = page.get_text("text")
        norm = unicodedata.normalize("NFKC", raw)
        if "تسري النصوص" not in norm and "لهذ" not in norm:
            continue

        print(f"\n########## PAGE {page_index + 1} ##########")
        for line_no, line in enumerate(norm.split("\n")):
            if any(token in line for token in ["لهذ", "تسري", "النصوص", "فحواها"]):
                print(f"  line {line_no:3d}: {line!r}")

        # Show every line of the paragraph, not just matches.
        print("\n  --- all normalized lines containing article 1 body ---")
        started = False
        for line_no, line in enumerate(norm.split("\n")):
            if "تسري النصوص" in line:
                started = True
            if started:
                print(f"  {line_no:3d}: {line!r}")
            if started and "العدالة" in line:
                break
        break


if __name__ == "__main__":
    main()
