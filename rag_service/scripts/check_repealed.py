"""Confirm that the 'missing' article ranges are repealed (ملغاة), not absent."""

from __future__ import annotations

import re

from app.ingest.pdf import read_pdf

PDF_PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def main() -> None:
    doc = read_pdf(PDF_PATH)
    flat = " ".join(doc.full_text.split())

    print("=== ALL 'ملغاة' OCCURRENCES ===")
    for match in re.finditer("ملغاة", flat):
        start = max(0, match.start() - 110)
        end = min(len(flat), match.end() + 40)
        print(f"  ...{flat[start:end]}...")

    print("\n=== CONTEXT AROUND 1020..1024 ===")
    for needle in ["1020", "1021", "1022", "1023", "1024"]:
        index = flat.find(needle)
        if index != -1:
            print(f"\n[{needle}] ...{flat[max(0, index - 160):index + 120]}...")


if __name__ == "__main__":
    main()
