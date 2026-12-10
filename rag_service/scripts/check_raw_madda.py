"""Check whether genuine madda and corrupted kaf differ at the RAW
(pre-NFKC) codepoint level.

If genuine ALEF-MADDA is stored as a presentation form (U+FE81/U+FE82)
while the corrupted KAF is stored as U+0622 directly (or vice versa),
we can fix the corruption without any word whitelist.
"""

from __future__ import annotations

import unicodedata

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def codepoints(text: str) -> str:
    return " ".join(f"U+{ord(ch):04X}" for ch in text)


def find_raw_contexts(document, needles: list[str], limit: int = 3):
    """Search RAW page text for needles and print codepoints around them."""
    for needle in needles:
        print(f"\n=== searching raw for {needle!r} ===")
        found = 0
        for page in document:
            raw = page.get_text("text")
            start = 0
            while found < limit:
                index = raw.find(needle, start)
                if index == -1:
                    break
                snippet = raw[max(0, index - 6) : index + len(needle) + 6]
                print(f"  raw     : {snippet!r}")
                print(f"  codepnts: {codepoints(snippet)}")
                print(f"  nfkc    : {unicodedata.normalize('NFKC', snippet)!r}")
                print()
                found += 1
                start = index + 1
            if found >= limit:
                break


def main() -> None:
    document = pymupdf.open(PATH)

    # Genuine madda words (should stay آ)
    # Corrupted kaf words (آ should become ك)
    find_raw_contexts(
        document,
        needles=["آخر", "آثار", "آان", "آانت"],
        limit=2,
    )

    # Also list which raw codepoints map to آ under NFKC
    raw_all = "\n".join(p.get_text("text") for p in document)
    from collections import Counter

    mapping = Counter()
    for ch in raw_all:
        if unicodedata.normalize("NFKC", ch) == "\u0622":
            mapping[f"U+{ord(ch):04X}"] += 1
    print("\n=== RAW CODEPOINTS THAT NFKC-MAP TO آ ===")
    for cp, count in mapping.most_common():
        try:
            name = unicodedata.name(chr(int(cp[2:], 16)))
        except ValueError:
            name = "?"
        print(f"  {cp}  count={count:6d}  {name}")


if __name__ == "__main__":
    main()
