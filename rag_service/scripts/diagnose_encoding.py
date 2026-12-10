"""Diagnose the Arabic encoding corruption in the Civil Code PDF.

Symptom: the word `المحاكم` is extracted as `المحاآم`, i.e. the letter
KAF (U+0643) seems to be replaced by ALEF WITH MADDA (U+0622).

Questions this script answers:
1. Which fonts are used, and do they all show the same corruption?
2. Does a correct KAF ever appear?
3. How many genuine ALEF-MADDA words exist vs corrupted ones?
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def main() -> None:
    document = pymupdf.open(PATH)

    fonts = Counter()
    madda_by_font = defaultdict(int)
    kaf_by_font = defaultdict(int)
    sample_madda = defaultdict(list)

    for page in document:
        data = page.get_text("dict")
        for block in data.get("blocks", []):
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    font = span.get("font", "?")
                    text = span.get("text", "")
                    fonts[font] += 1
                    madda_by_font[font] += text.count("\u0622")  # آ
                    kaf_by_font[font] += text.count("\u0643")    # ك
                    if "\u0622" in text and len(sample_madda[font]) < 3:
                        sample_madda[font].append(text[:80])

    print("=== FONTS (span count) ===")
    for font, count in fonts.most_common():
        print(
            f"{font:35s} spans={count:6d}  "
            f"kaf={kaf_by_font[font]:6d}  madda={madda_by_font[font]:6d}"
        )

    print("\n=== MADDA SAMPLES PER FONT ===")
    for font, samples in sample_madda.items():
        print(f"\n[{font}]")
        for sample in samples:
            print(f"  {sample!r}")

    # Whole-document counts
    full = "\n".join(page.get_text("text") for page in document)
    full = unicodedata.normalize("NFKC", full)
    print("\n=== WHOLE DOCUMENT ===")
    print(f"kaf  (ك U+0643): {full.count(chr(0x0643))}")
    print(f"madda(آ U+0622): {full.count(chr(0x0622))}")

    # Look for words that contain a correct kaf, to prove the char is not banned
    words_with_kaf = re.findall(r"\S*" + chr(0x0643) + r"\S*", full)
    print(f"words containing correct kaf: {len(words_with_kaf)}")
    print("examples:", words_with_kaf[:15])


if __name__ == "__main__":
    main()
