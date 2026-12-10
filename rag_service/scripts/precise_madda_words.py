"""Precise extraction: for each madda character, walk the exact word it
belongs to in the RAW text, then NFKC-normalize that word only.

This avoids window bleed from neighbouring words.
"""

from __future__ import annotations

import unicodedata
from collections import Counter

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"

# Arabic block ranges (base + presentation forms)
def is_arabic(ch: str) -> bool:
    code = ord(ch)
    return (
        0x0600 <= code <= 0x06FF
        or 0x0750 <= code <= 0x077F
        or 0xFB50 <= code <= 0xFDFF
        or 0xFE70 <= code <= 0xFEFF
    )


def exact_word(raw: str, index: int) -> str:
    start = index
    while start > 0 and is_arabic(raw[start - 1]):
        start -= 1
    end = index
    while end < len(raw) and is_arabic(raw[end]):
        end += 1
    return unicodedata.normalize("NFKC", raw[start:end])


def main() -> None:
    document = pymupdf.open(PATH)

    buckets = {"U+0622": Counter(), "U+FE81/FE82": Counter()}

    for page in document:
        raw = page.get_text("text")
        for index, ch in enumerate(raw):
            if ch == "\u0622":
                word = exact_word(raw, index)
                buckets["U+0622"][word] += 1
            elif ch in ("\ufe81", "\ufe82"):
                word = exact_word(raw, index)
                buckets["U+FE81/FE82"][word] += 1

    for name, counter in buckets.items():
        print(f"\n=== {name} : {sum(counter.values())} occurrences, "
              f"{len(counter)} distinct ===")
        for word, count in counter.most_common(60):
            print(f"{count:5d}  {word}")


if __name__ == "__main__":
    main()
