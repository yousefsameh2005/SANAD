"""Check whether PyMuPDF exposes glyph IDs (get_texttrace).

If it does, we can build a definitive glyph -> character map and fix the
corrupted KAF without guessing from Unicode codepoints.
"""

from __future__ import annotations

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def main() -> None:
    print("pymupdf version:", pymupdf.__version__)
    document = pymupdf.open(PATH)
    page = document[0]

    has_trace = hasattr(page, "get_texttrace")
    print("has get_texttrace:", has_trace)
    if not has_trace:
        return

    trace = page.get_texttrace()
    print("trace spans:", len(trace))
    if not trace:
        return

    first = trace[0]
    print("span keys:", list(first.keys()))
    chars = first.get("chars", [])
    print("first span chars:", len(chars))
    for item in chars[:12]:
        print("  ", item)


if __name__ == "__main__":
    main()
