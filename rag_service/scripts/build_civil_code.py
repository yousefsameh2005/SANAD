"""Build the Civil Code article corpus as JSONL.

Outputs
-------
data/processed/civil_code_articles.jsonl
    One JSON object per article, aligned with the `LegalArticle` contract.

data/processed/civil_code_manifest.json
    Source metadata, checksum, and audit data (repealed ranges, missing
    numbers). The source is NOT auto-approved: approval_status stays
    PENDING_REVIEW until a human reviews it.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from app.ingest.articles import LegalArticle, find_repealed_ranges, split_articles
from app.ingest.corpus import (
    LegalSourceMeta,
    build_article_record,
    missing_article_numbers,
    repealed_numbers,
)
from app.ingest.pdf import read_pdf
from app.ingest.reflow import build_vocabulary, reflow_text
from app.shared.enums.statuses import LegalSourceType

ROOT = Path(__file__).resolve().parents[1]
PDF_PATH = Path(r"D:\Graduation Project\Data\القانون المدني.pdf")
OUT_DIR = ROOT / "data" / "processed"
JSONL_PATH = OUT_DIR / "civil_code_articles.jsonl"
MANIFEST_PATH = OUT_DIR / "civil_code_manifest.json"

SOURCE = LegalSourceMeta(
    legal_source_id="civil_code_131_1948",
    law_name="القانون المدني",
    law_number="131",
    law_year=1948,
    source_type=LegalSourceType.CIVIL_CODE,
    corpus_version="1.0.0",
)
EXPECTED_MAX = 1148


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    doc = read_pdf(PDF_PATH)
    raw_articles = split_articles(doc)
    repealed = find_repealed_ranges(doc.full_text)

    # Repair words that the PDF split across visual lines.
    vocabulary = build_vocabulary([doc.full_text])
    articles = [
        LegalArticle(
            number=article.number,
            text=reflow_text(article.text, vocabulary),
            page_start=article.page_start,
            page_end=article.page_end,
        )
        for article in raw_articles
    ]

    numbers = [article.number for article in articles]
    if numbers != sorted(numbers):
        raise SystemExit("ERROR: article numbers are not strictly increasing")
    if len(set(numbers)) != len(numbers):
        raise SystemExit("ERROR: duplicate article numbers in output")

    highest = max(numbers)
    repealed_set = repealed_numbers(repealed)
    missing = missing_article_numbers(numbers, repealed_set, highest)

    with JSONL_PATH.open("w", encoding="utf-8") as handle:
        for article in articles:
            record = build_article_record(SOURCE, article)
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    manifest = {
        "legal_source_id": SOURCE.legal_source_id,
        "law_name": SOURCE.law_name,
        "law_number": SOURCE.law_number,
        "law_year": SOURCE.law_year,
        "source_type": SOURCE.source_type.value,
        "corpus_version": SOURCE.corpus_version,
        "source_file": PDF_PATH.name,
        "source_path": str(PDF_PATH),
        "checksum_sha256": sha256_of(PDF_PATH),
        "pdf_pages": doc.page_count,
        "articles_extracted": len(articles),
        "article_number_min": min(numbers),
        "article_number_max": highest,
        "expected_max": EXPECTED_MAX,
        "repealed_ranges": repealed,
        "repealed_count": len(repealed_set),
        "missing_articles": missing,
        "approval_status": "PENDING_REVIEW",
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"articles written : {len(articles)}")
    print(f"number range     : {min(numbers)} .. {highest}")
    print(f"repealed ranges  : {repealed} ({len(repealed_set)} articles)")
    print(f"missing          : {missing}")
    print(f"jsonl            : {JSONL_PATH}")
    print(f"manifest         : {MANIFEST_PATH}")

    print("\n=== FIRST 3 ARTICLES ===")
    for article in articles[:3]:
        print(f"\n[المادة {article.number}] pages {article.page_start}-{article.page_end}")
        print("  " + article.text[:260].replace("\n", "\n  "))

    print("\n=== LAST 3 ARTICLES ===")
    for article in articles[-3:]:
        print(f"\n[المادة {article.number}] pages {article.page_start}-{article.page_end}")
        print("  " + article.text[:260].replace("\n", "\n  "))

    # Every number up to the highest must be accounted for: extracted,
    # repealed, or explicitly listed as missing.
    accounted = len(articles) + len(repealed_set) + len(missing)
    if accounted != highest:
        print(
            f"\nWARNING: {accounted} accounted numbers != highest {highest}; "
            "review the source."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
