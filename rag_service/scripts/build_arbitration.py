"""Build the Egyptian Arbitration Law (Law 27/1994) article corpus as JSONL.

Outputs
-------
data/processed/arbitration_articles.jsonl
    One JSON object per article, aligned with the `LegalArticle` contract.

data/processed/arbitration_manifest.json
    Source metadata, checksum, and audit data. The source is NOT auto-approved:
    `approval_status` stays `PENDING_REVIEW` until a human reviews it.

The PDF needs three corpus-specific repairs (see `app/ingest/arbitration.py`):

- the text layer uses Arabic presentation forms, folded by NFKC;
- some KAF glyphs are extracted as ALEF WITH MADDA (`آان` for `كان`);
- Arabic-Indic digit runs are stored in visual order (`٤٩٩١` for `١٩٩٤`), so
  headings, article cross-references, decree numbers, and dates are reversed.

The amendment laws after article 58 are separate instruments and are excluded.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from app.ingest.arbitration import (
    ARBITRATION_MAX_ARTICLE,
    read_arbitration_pdf,
    split_arbitration_articles,
)
from app.ingest.corpus import LegalSourceMeta, build_article_record
from app.shared.enums.statuses import LegalSourceType

ROOT = Path(__file__).resolve().parents[1]
PDF_PATH = Path(
    r"D:\Graduation Project\Data\قانون التحكيم ف المواد المدنية والتجارية.pdf"
)
OUT_DIR = ROOT / "data" / "processed"
JSONL_PATH = OUT_DIR / "arbitration_articles.jsonl"
MANIFEST_PATH = OUT_DIR / "arbitration_manifest.json"

SOURCE = LegalSourceMeta(
    legal_source_id="arbitration_law_27_1994",
    law_name="قانون التحكيم في المواد المدنية والتجارية",
    law_number="27",
    law_year=1994,
    source_type=LegalSourceType.OTHER_STATUTE,
    corpus_version="1.0.0",
)
EXPECTED_MAX = ARBITRATION_MAX_ARTICLE


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    doc = read_arbitration_pdf(PDF_PATH)
    articles = split_arbitration_articles(doc)

    numbers = [article.number for article in articles]
    if numbers != sorted(numbers):
        raise SystemExit("ERROR: article numbers are not strictly increasing")
    if len(set(numbers)) != len(numbers):
        raise SystemExit("ERROR: duplicate article numbers in output")
    if not numbers:
        raise SystemExit("ERROR: no articles extracted")

    highest = max(numbers)
    missing = [
        number for number in range(1, highest + 1) if number not in set(numbers)
    ]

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
        "repealed_ranges": [],
        "repealed_count": 0,
        "missing_articles": missing,
        "repairs": {
            "presentation_forms_nfkc": True,
            "broken_kaf_glyph": True,
            "visual_digit_run_order": True,
            "page_furniture_removed": True,
            "leading_table_of_contents_excluded": True,
            "amendment_appendix_removed": True,
        },
        "approval_status": "PENDING_REVIEW",
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"articles written : {len(articles)}")
    print(f"number range     : {min(numbers)} .. {highest}")
    print(f"missing          : {missing}")
    print(f"jsonl            : {JSONL_PATH}")
    print(f"manifest         : {MANIFEST_PATH}")

    if len(articles) != EXPECTED_MAX or missing:
        print(
            f"\nWARNING: expected {EXPECTED_MAX} articles; "
            f"got {len(articles)} with {len(missing)} missing."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
