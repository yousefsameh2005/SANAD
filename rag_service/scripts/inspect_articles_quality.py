"""Quality check for the generated Civil Code article corpus."""

from __future__ import annotations

import json
import re
from pathlib import Path

JSONL_PATH = Path(
    r"D:\Graduation Project\rag_service\data\processed\civil_code_articles.jsonl"
)

# A long word followed by a single Arabic letter is often a missed mid-word
# split. Restrict to letters (not punctuation) by excluding U+0600..U+0620.
SUSPICIOUS_RE = re.compile(r"[\u0621-\u064A]{3,} [\u0621-\u064A](?=[\s.،])")


def main() -> None:
    records = [
        json.loads(line)
        for line in JSONL_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    print(f"articles: {len(records)}")

    lengths = [len(r["article_text"]) for r in records]
    print(f"text length: min={min(lengths)} max={max(lengths)} avg={sum(lengths)//len(lengths)}")
    print(f"empty bodies: {sum(1 for n in lengths if n == 0)}")

    by_number = {r["article_number"]: r for r in records}
    for number in [147, 374, 1148]:
        record = by_number.get(number)
        if not record:
            continue
        print(f"\n=== ARTICLE {number} (pages {record['page_number']}-{record['page_end']}) ===")
        print(record["article_text"][:900])

    suspicious = []
    for record in records:
        for match in SUSPICIOUS_RE.finditer(record["article_text"]):
            suspicious.append((record["article_number"], match.group(0)))

    print(f"\nsuspicious single-letter splits: {len(suspicious)}")
    for number, snippet in suspicious[:20]:
        print(f"  article {number}: {snippet!r}")


if __name__ == "__main__":
    main()
