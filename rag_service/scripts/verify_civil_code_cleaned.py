"""End-to-end verification of Arabic normalization on the actual Civil Code PDF.

Questions answered:
1. Did 'المحاكم', 'كان', 'الشركة', 'التركة', 'الوكالة' return to proper spelling?
2. Did genuine madda words ('آخر', 'آثار', 'الآتية', 'المنشآت') survive unharmed?
3. How many articles can we detect and parse cleanly?
"""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from app.ingest.arabic import normalize_arabic

PDF_PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def main() -> None:
    doc = pymupdf.open(PDF_PATH)
    raw_pages = [page.get_text("text") for page in doc]

    # Normalize all pages with our repair logic
    clean_pages = [normalize_arabic(page, fix_kaf=True) for page in raw_pages]
    full_text = "\n\n".join(clean_pages)

    print("=== 1. VERIFY REPAIRED KAF WORDS ===")
    repaired_checks = ["المحاكم", "كان", "كانت", "الشركة", "الشركاء", "التركة", "الوكالة", "الوكيل", "أكثر", "أركان"]
    for word in repaired_checks:
        count = len(re.findall(r"\b" + word + r"\b", full_text))
        print(f"  {word:12s}: found {count:4d} times")

    print("\n=== 2. VERIFY GENUINE MADDA PRESERVED ===")
    madda_checks = ["آخر", "الآخر", "الآخرين", "آثار", "الآثار", "الآتية", "المنشآت", "منشآت"]
    for word in madda_checks:
        count = len(re.findall(r"\b" + word + r"\b", full_text))
        print(f"  {word:12s}: found {count:4d} times")

    print("\n=== 3. CHECK SAMPLES OF EXTRACTED TEXT ===")
    # Print the famous Article 1 and Article 147 (Pacta sunt servanda)
    for art_no in ["1", "147", "374"]:
        pattern = rf"(مادة {art_no}\s*–.*?)(?=\nمادة \d+|\Z)"
        match = re.search(pattern, full_text, re.DOTALL)
        if match:
            sample = match.group(1).strip()
            print(f"\n[المادة {art_no}]")
            # print first 250 chars of the article
            print("  " + sample[:300].replace("\n", "\n  "))


if __name__ == "__main__":
    main()
