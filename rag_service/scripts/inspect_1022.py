"""Inspect the text between article 1021 and article 1023 to find article 1022."""

from __future__ import annotations

from app.ingest.pdf import read_pdf

PDF_PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def main() -> None:
    doc = read_pdf(PDF_PATH)
    flat = " ".join(doc.full_text.split())

    start = flat.find("مادة 1021")
    end = flat.find("مادة 1023")
    print(f"1021 at {start}, 1023 at {end}")
    if start == -1 or end == -1:
        return

    between = flat[start:end]
    print(f"length between: {len(between)}")
    print("\n=== FULL TEXT BETWEEN 1021 AND 1023 ===")
    print(between)

    # Also search for any spacing variants of 1022
    print("\n=== SEARCH FOR 1022 VARIANTS ===")
    for variant in ["1022", "10 22", "102 2", "١٠٢٢"]:
        idx = flat.find(variant)
        print(f"  {variant!r}: {idx}")


if __name__ == "__main__":
    main()
