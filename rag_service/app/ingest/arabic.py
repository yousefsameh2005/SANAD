"""Arabic text normalization for SANAD ingestion.

Why this module exists
----------------------
Arabic PDFs are rarely "clean Unicode". The Civil Code PDF in `Data/` has a
broken font where one KAF glyph (glyph id 987) is mapped to ALEF WITH MADDA
(`U+0622`). So `المحاكم` is extracted as `المحاآم`, `كان` as `آان`, and so on.

We verified with PyMuPDF `get_texttrace()` that:

    glyph 985 -> U+0643 (correct KAF)
    glyph 987 -> U+0622 (broken KAF)          <-- must become KAF
    glyph 897/898 -> U+FE81/FE82 (real MADDA)
    glyph 1013/1014 -> U+FEF5/FEF6 (LAM + real MADDA)

Therefore, at the text level, the fix is exact:

    replace U+0622 with U+0643 BEFORE NFKC

Order matters: real MADDA lives in presentation forms (`FE81`, `FE82`,
`FEF5`, `FEF6`). NFKC later decomposes those into proper `آ`. If we replaced
`U+0622` *after* NFKC, we would also corrupt the real MADDA produced by those
ligatures.

This rule is corpus-specific. It is applied only through the legal-PDF
ingestion path, not to case documents or user input.
"""

from __future__ import annotations

import re
import unicodedata

# ---------------------------------------------------------------------------
# Codepoints
# ---------------------------------------------------------------------------

BROKEN_KAF = "\u0622"   # آ  — in this PDF this is actually a KAF glyph
REAL_KAF = "\u0643"     # ك
TATWEEL = "\u0640"

# Arabic diacritics (harakat) and Quranic marks we remove for retrieval.
DIACRITICS_RE = re.compile(r"[\u064B-\u0652\u0670\u06D6-\u06ED]")

# Arabic-Indic and extended Arabic-Indic digits.
ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
ASCII_DIGITS = "0123456789"
DIGIT_TRANSLATION = str.maketrans(
    ARABIC_DIGITS + PERSIAN_DIGITS,
    ASCII_DIGITS + ASCII_DIGITS,
)


def fix_broken_kaf(raw: str) -> str:
    """Replace the broken KAF glyph (extracted as U+0622) with a real KAF.

    Must run on the raw extraction, before `unicodedata.normalize("NFKC", ...)`.
    """
    return raw.replace(BROKEN_KAF, REAL_KAF)


def normalize_arabic(raw: str, *, fix_kaf: bool = True) -> str:
    """Normalize extracted Arabic text for storage and retrieval.

    Steps:
    1. Optionally repair the corpus-specific broken KAF glyph.
    2. NFKC: presentation forms -> standard Arabic letters.
    3. Remove tatweel (kashida) and diacritics.
    4. Convert Arabic-Indic digits to ASCII digits.
    5. Collapse whitespace but keep line breaks meaningful.
    """
    text = raw
    if fix_kaf:
        text = fix_broken_kaf(text)

    text = unicodedata.normalize("NFKC", text)
    text = text.replace(TATWEEL, "")
    text = DIACRITICS_RE.sub("", text)
    text = text.translate(DIGIT_TRANSLATION)

    # Normalize spaces and tabs, keep newlines.
    text = re.sub(r"[ \t\u00A0]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()
