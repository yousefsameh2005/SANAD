"""Compare PyMuPDF extraction modes to see which one preserves whole words.

The default `get_text("text")` splits some Arabic words across lines
(e.g. `لهذ\\nه`). We test:
- default text
- text with sort=True
- blocks
"""

from __future__ import annotations

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def show(label: str, text: str, limit: int = 700) -> None:
    print(f"\n=== {label} ===")
    print(text[:limit])


def main() -> None:
    doc = pymupdf.open(PATH)
    page = doc[0]

    show("DEFAULT", page.get_text("text"))
    show("SORTED", page.get_text("text", sort=True))

    print("\n=== BLOCKS ===")
    for index, block in enumerate(page.get_text("blocks")):
        if index >= 4:
            break
        print(f"\n[block {index}] bbox={block[:4]}")
        print(block[4][:400])


if __name__ == "__main__":
    main()
