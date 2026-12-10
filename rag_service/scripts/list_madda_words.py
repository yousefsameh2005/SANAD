"""List every distinct word containing ALEF-MADDA (آ) to separate
genuine madda words from corrupted KAF words.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"
MADDA = "\u0622"  # آ


def main() -> None:
    document = pymupdf.open(PATH)
    full = unicodedata.normalize("NFKC", "\n".join(p.get_text("text") for p in document))

    # Normalize whitespace, keep Arabic word characters
    full = re.sub(r"[ \t]+", " ", full)

    words = re.findall(r"[\u0600-\u06FF\u0750-\u077F]+", full)
    with_madda = [w for w in words if MADDA in w]
    counts = Counter(with_madda)

    print(f"total words: {len(words)}")
    print(f"words with madda: {len(with_madda)}  (distinct {len(counts)})")
    print(f"total madda occurrences: {sum(counts.values())}")
    print()

    for word, count in counts.most_common():
        print(f"{count:5d}  {word}")


if __name__ == "__main__":
    main()
