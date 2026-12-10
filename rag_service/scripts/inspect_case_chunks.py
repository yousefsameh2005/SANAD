"""Print the chunk inventory for every fixture case (diagnostic helper)."""

from __future__ import annotations

import json
from pathlib import Path

from app.ingest.case_chunks import build_case_chunks
from app.shared.schemas.member1 import Member1Output

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


def main() -> None:
    for case_dir in sorted(FIXTURES_DIR.glob("case_*")):
        manifest = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        from uuid import UUID

        org = UUID(manifest["organization_id"])
        case = UUID(manifest["case_id"])
        print(f"\n=== {case_dir.name} ({manifest['subject']}) ===")
        for item in manifest["documents"]:
            raw = json.loads(
                (case_dir / item["path"]).read_text(encoding="utf-8")
            )
            document = Member1Output.model_validate(raw)
            chunks = build_case_chunks(document, organization_id=org, case_id=case)
            counts = {}
            for chunk in chunks:
                counts[chunk.chunk_type] = counts.get(chunk.chunk_type, 0) + 1
            print(f"\n  {item['filename']}: {len(chunks)} chunks {counts}")
            for chunk in chunks:
                preview = chunk.content.replace("\n", " ")[:70]
                label = chunk.clause_label or chunk.chunk_type
                print(
                    f"    p{chunk.page_number} [{label}] "
                    f"{chunk.start_char}-{chunk.end_char} :: {preview}"
                )


if __name__ == "__main__":
    main()
