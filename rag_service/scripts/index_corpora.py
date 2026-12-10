"""Load the built corpora into PostgreSQL + pgvector.

Run after the builds:

    python scripts/build_civil_code.py
    python scripts/build_constitution.py
    python scripts/build_arbitration.py
    python scripts/build_case_fixtures.py
    python scripts/index_corpora.py

The whole load is one transaction: a failure leaves the previous index intact.
Re-running is idempotent -- rows in each scope are upserted and stale rows in
that same scope are deleted. Each statute is its own scope, so loading the
Constitution never deletes Civil Code rows.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from psycopg import Connection

from app.embed.ollama import from_env
from app.store.db import connect, embedding_dim, ensure_schema
from app.store.indexer import (
    IndexStats,
    index_case_chunks,
    index_legal,
    load_case_fixtures,
    load_legal_jsonl,
    verify_index,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LEGAL = ROOT / "data" / "processed" / "civil_code_articles.jsonl"
DEFAULT_LEGAL_MANIFEST = ROOT / "data" / "processed" / "civil_code_manifest.json"
DEFAULT_CONSTITUTION = ROOT / "data" / "processed" / "constitution_articles.jsonl"
DEFAULT_CONSTITUTION_MANIFEST = (
    ROOT / "data" / "processed" / "constitution_manifest.json"
)
DEFAULT_ARBITRATION = ROOT / "data" / "processed" / "arbitration_articles.jsonl"
DEFAULT_ARBITRATION_MANIFEST = ROOT / "data" / "processed" / "arbitration_manifest.json"
DEFAULT_FIXTURES = ROOT / "fixtures"
DEFAULT_CASES = ("case_001", "case_002")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legal-jsonl", type=Path, default=DEFAULT_LEGAL)
    parser.add_argument("--legal-manifest", type=Path, default=DEFAULT_LEGAL_MANIFEST)
    parser.add_argument("--constitution-jsonl", type=Path, default=DEFAULT_CONSTITUTION)
    parser.add_argument(
        "--constitution-manifest", type=Path, default=DEFAULT_CONSTITUTION_MANIFEST
    )
    parser.add_argument("--arbitration-jsonl", type=Path, default=DEFAULT_ARBITRATION)
    parser.add_argument(
        "--arbitration-manifest", type=Path, default=DEFAULT_ARBITRATION_MANIFEST
    )
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--skip-legal", action="store_true")
    parser.add_argument("--skip-constitution", action="store_true")
    parser.add_argument("--skip-arbitration", action="store_true")
    parser.add_argument("--skip-case", action="store_true")
    return parser.parse_args()


def load_legal_corpus(
    conn: Connection, jsonl: Path, manifest_path: Path, embedder
) -> IndexStats:
    records = load_legal_jsonl(jsonl)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    approval_status = manifest.get("approval_status", "PENDING_REVIEW")
    first = records[0]
    print(
        f"legal: embedding {len(records)} articles "
        f"from {first.legal_source_id} v{first.corpus_version} "
        f"(approval={approval_status}) ..."
    )
    stats = index_legal(
        conn,
        records,
        embedder,
        embedding_model=embedder.model,
        approval_status=approval_status,
    )
    print(f"legal: {stats}")
    return stats


def main() -> int:
    args = parse_args()
    cases = tuple(args.cases) if args.cases else DEFAULT_CASES

    with connect() as conn:
        ensure_schema(conn)
        dimension = embedding_dim()
        embedder = from_env()
        print(f"embedding model: {embedder.model} (dimension {dimension})\n")

        try:
            with conn.transaction():
                if not args.skip_legal:
                    load_legal_corpus(
                        conn, args.legal_jsonl, args.legal_manifest, embedder
                    )

                if not args.skip_constitution:
                    load_legal_corpus(
                        conn,
                        args.constitution_jsonl,
                        args.constitution_manifest,
                        embedder,
                    )

                if not args.skip_arbitration:
                    load_legal_corpus(
                        conn,
                        args.arbitration_jsonl,
                        args.arbitration_manifest,
                        embedder,
                    )

                if not args.skip_case:
                    chunks = load_case_fixtures(args.fixtures, cases)
                    print(f"\ncase: embedding {len(chunks)} chunks from {cases} ...")
                    case_stats = index_case_chunks(
                        conn,
                        chunks,
                        embedder,
                        embedding_model=embedder.model,
                    )
                    print(f"case:  {case_stats}")

            report = verify_index(conn, dimension)
        finally:
            embedder.close()

    print("\nverification")
    for key, value in report.items():
        print(f"  {key}: {value}")

    if report["legal_missing_embeddings"] or report["case_missing_embeddings"]:
        print("\nERROR: some rows have no embedding")
        return 1
    if report["legal_wrong_dimension"] or report["case_wrong_dimension"]:
        print(f"\nERROR: embeddings must all be {dimension}-dimensional")
        return 1

    if report["legal_approval_status"].get("PENDING_REVIEW"):
        print(
            "\nWARNING: legal chunks are PENDING_REVIEW. Retrieval must opt in "
            "to unapproved sources explicitly; production must require APPROVED."
        )

    print("\nindex ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
