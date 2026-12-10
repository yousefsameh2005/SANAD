"""Build a (font, glyph_id) -> unicode map from get_texttrace and inspect
which glyphs carry U+0622 (madda) vs U+0643 (kaf).
"""

from __future__ import annotations

from collections import defaultdict

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def main() -> None:
    document = pymupdf.open(PATH)

    glyph_unicode: dict[tuple[str, int], set[int]] = defaultdict(set)
    unicode_glyph: dict[tuple[str, int], set[int]] = defaultdict(set)

    for page in document:
        for span in page.get_texttrace():
            font = span.get("font", "?")
            for char in span.get("chars", []):
                unicode_cp, glyph_id = char[0], char[1]
                glyph_unicode[(font, glyph_id)].add(unicode_cp)
                unicode_glyph[(font, unicode_cp)].add(glyph_id)

    print("=== glyphs that map to U+0622 (madda) ===")
    for (font, glyph), unicodes in glyph_unicode.items():
        if 0x0622 in unicodes:
            print(f"  font={font} glyph={glyph} -> unicodes={[hex(u) for u in unicodes]}")

    print("\n=== glyphs that map to U+0643 (kaf) ===")
    for (font, glyph), unicodes in glyph_unicode.items():
        if 0x0643 in unicodes:
            print(f"  font={font} glyph={glyph} -> unicodes={[hex(u) for u in unicodes]}")

    print("\n=== glyphs that map to U+FE81/U+FE82/U+FEF5/U+FEF6 ===")
    for (font, glyph), unicodes in glyph_unicode.items():
        if unicodes & {0xFE81, 0xFE82, 0xFEF5, 0xFEF6}:
            print(f"  font={font} glyph={glyph} -> unicodes={[hex(u) for u in unicodes]}")


if __name__ == "__main__":
    main()
