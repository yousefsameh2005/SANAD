"""Find the raw encoding of words that contain a genuine madda but were
reported as 'NOT FOUND' by exact-word extraction.

We normalize the raw text to NFKC, locate a target substring, then map the
position back is hard; instead we scan a sliding window of raw chars and
report any window whose NFKC contains the target.
"""

from __future__ import annotations

import unicodedata

import pymupdf

PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"
TARGETS = ["الآتية", "الآثار", "الآداب", "الآخر", "الآن"]


def main() -> None:
    document = pymupdf.open(PATH)
    raw_all = "\n".join(p.get_text("text") for p in document)

    for target in TARGETS:
        print(f"\n=== target {target!r} ===")
        hits = 0
        # slide over raw, normalize windows of length len(target)+4
        width = len(target) + 6
        for start in range(0, len(raw_all) - width):
            window = raw_all[start : start + width]
            norm = unicodedata.normalize("NFKC", window)
            if target in norm:
                print(f"  raw     : {window!r}")
                print("  codepnts: " + " ".join(f"U+{ord(c):04X}" for c in window))
                print(f"  norm    : {norm!r}")
                hits += 1
                if hits >= 2:
                    break
        if hits == 0:
            print("  (not found in any window)")


if __name__ == "__main__":
    main()
