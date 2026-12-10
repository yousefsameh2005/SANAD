"""Temporary inspection helper for the Civil Code PDF.

We want to see:
- how article headings look after NFKC normalization,
- whether they start a line or appear inline,
- how many duplicate article numbers exist.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"

ARTICLE_RE = re.compile(r"(?m)^[ \t]*(?:ال)?م\s*ا\s*د\s*ة\s*\(?\s*([0-9٠-٩]+)\s*\)?")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u0640", "")
    text = re.sub(r"[\u064B-\u0652]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text


def main() -> None:
    document = pymupdf.open(PATH)
    pages = [normalize(page.get_text("text")) for page in document]
    full_text = "\n".join(pages)

    print("=== FIRST 1200 CHARS ===")
    print(full_text[:1200])

    matches = list(ARTICLE_RE.finditer(full_text))
    print(f"\n=== ANCHORED HEADINGS: {len(matches)} ===")
    for match in matches[:8]:
        start = max(0, match.start() - 60)
        end = min(len(full_text), match.end() + 160)
        print(repr(full_text[start:end]))
        print("---")

    numbers = [int(m.group(1).translate(DIGITS)) for m in matches]
    duplicates = [(n, c) for n, c in Counter(numbers).most_common(10) if c > 1]
    print(f"\n=== TOP DUPLICATES: {duplicates} ===")

    print(f"\n=== ALEF-MADDA 'آ' COUNT: {full_text.count('آ')} ===")
    for match in list(re.finditer("آ", full_text))[:10]:
        print(repr(full_text[max(0, match.start() - 20) : match.start() + 20]))

    tokens = re.findall(r"\S+", full_text)
    single_letters = [
        token for token in tokens if len(token) == 1 and "\u0600" <= token <= "\u06FF"
    ]
    print(f"\n=== SINGLE-LETTER TOKENS: {len(single_letters)} ===")
    print(Counter(single_letters).most_common(10))


if __name__ == "__main__":
    main()
