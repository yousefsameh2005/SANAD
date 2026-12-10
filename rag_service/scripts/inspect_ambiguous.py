"""Inspect context of the few ambiguous FE81/FE82 words to confirm they are
genuine madda (not corrupted kaf).
"""

from __future__ import annotations

import unicodedata

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"
WORDS = ["آذنته", "آلت", "آي", "آيل", "بآت", "بآي"]


def main() -> None:
    document = pymupdf.open(PATH)
    raw_all = "\n".join(p.get_text("text") for p in document)
    norm_all = unicodedata.normalize("NFKC", raw_all)

    for word in WORDS:
        print(f"\n=== {word!r} ===")
        start = 0
        count = 0
        while count < 3:
            index = norm_all.find(word, start)
            if index == -1:
                break
            context = norm_all[max(0, index - 60) : index + len(word) + 60]
            context = " ".join(context.split())
            print(f"  ...{context}...")
            start = index + 1
            count += 1
        if count == 0:
            print("  (not found)")


if __name__ == "__main__":
    main()
