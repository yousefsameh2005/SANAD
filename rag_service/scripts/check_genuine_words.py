"""Focused check on known genuine-madda words.

For each known genuine word, show which raw codepoint produced its madda
(U+0622 vs U+FE81/FE82). If a genuine word is produced by U+0622, then
'U+0622 -> ك' would corrupt it.
"""

from __future__ import annotations

import unicodedata
from collections import Counter

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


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

    # word -> Counter of raw codepoint that carried the madda
    word_sources: dict[str, Counter] = {}

    for page in document:
        raw = page.get_text("text")
        for index, ch in enumerate(raw):
            if ch in ("\u0622", "\ufe81", "\ufe82"):
                word = exact_word(raw, index)
                label = "U+0622" if ch == "\u0622" else "FE81/FE82"
                word_sources.setdefault(word, Counter())[label] += 1

    known_genuine = [
        "الآتية", "الآتيتين", "آثار", "الآثار", "الآداب", "للآداب",
        "آخر", "الآخر", "الآخرين", "للآخر", "المنشآت", "منشآت",
        "الآن", "آمن", "آية", "آل",
    ]

    print("=== KNOWN GENUINE WORDS: which raw codepoint? ===")
    for word in known_genuine:
        sources = word_sources.get(word)
        if sources:
            print(f"  {word:12s} -> {dict(sources)}")
        else:
            print(f"  {word:12s} -> NOT FOUND (maybe split/spaced)")

    print("\n=== ALL DISTINCT WORDS whose madda came from U+FE81/FE82 ===")
    for word, sources in sorted(word_sources.items()):
        if sources.get("FE81/FE82"):
            print(f"  {word:20s} {dict(sources)}")


if __name__ == "__main__":
    main()
