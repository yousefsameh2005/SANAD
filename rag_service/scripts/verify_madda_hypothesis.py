"""Verify the discrimination hypothesis:

  raw U+0622          -> corrupted KAF  (should become ك)
  raw U+FE81 / U+FE82 -> genuine MADDA  (should stay آ)

We normalize the whole page to NFKC but remember, for each madda, which raw
codepoint produced it, then print the word around it.
"""

from __future__ import annotations

import re
import unicodedata

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def words_with_madda(document, raw_codepoints: set[int], limit: int = 40):
    results = []
    for page in document:
        raw = page.get_text("text")
        for match in re.finditer("[\u0622\ufe81\ufe82]", raw):
            raw_cp = ord(match.group(0))
            if raw_cp not in raw_codepoints:
                continue
            # Take a window, normalize, extract the word containing madda
            window = raw[max(0, match.start() - 15) : match.end() + 15]
            normalized = unicodedata.normalize("NFKC", window)
            # find the arabic word containing آ
            for word_match in re.finditer(r"[\u0600-\u06FF]+", normalized):
                if "\u0622" in word_match.group(0):
                    results.append(word_match.group(0))
                    break
            if len(results) >= limit:
                return results
    return results


def main() -> None:
    document = pymupdf.open(PATH)

    print("=== WORDS FROM raw U+0622 (expected: corrupted KAF) ===")
    for word in words_with_madda(document, {0x0622}, limit=40):
        print(f"  {word}")

    print("\n=== WORDS FROM raw U+FE81 / U+FE82 (expected: genuine MADDA) ===")
    for word in words_with_madda(document, {0xFE81, 0xFE82}, limit=40):
        print(f"  {word}")


if __name__ == "__main__":
    main()
