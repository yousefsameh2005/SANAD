"""Check whether letters are genuinely missing in the PDF text layer."""

from __future__ import annotations

from app.ingest.pdf import read_pdf

PDF_PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"


def main() -> None:
    doc = read_pdf(PDF_PATH)
    flat = " ".join(doc.full_text.split())

    for token in ["بيعه", "بعه", "الموازنة", "الم وازنة", "أبنية", "أبني ة"]:
        count = flat.count(token)
        print(f"{token!r}: {count}")
        if count:
            index = flat.find(token)
            print("   ..." + flat[max(0, index - 70) : index + 70] + "...")


if __name__ == "__main__":
    main()
