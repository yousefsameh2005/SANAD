"""Measure retrieval quality on the golden set (no LLM involved).

Usage:

    python scripts/evaluate_retrieval.py --allow-pending

`--allow-pending` is required while the Civil Code corpus is still
`PENDING_REVIEW`. Without it, the script refuses to evaluate an unapproved
source, which is the safe production default.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from app.embed.ollama import from_env
from app.eval.golden_set import load_golden_set
from app.eval.recall import evaluate_retrieval
from app.retrieval.search import MODES
from app.store.db import connect

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GOLDEN = ROOT / "evals" / "golden_set_v0.json"
DEFAULT_FIXTURES = ROOT / "fixtures"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument(
        "--mode", action="append", choices=MODES, dest="modes", help="repeatable"
    )
    parser.add_argument(
        "--k", action="append", type=int, dest="k_values", help="repeatable"
    )
    parser.add_argument("--allow-pending", action="store_true")
    parser.add_argument("--details", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    modes = tuple(args.modes) if args.modes else MODES
    k_values = tuple(sorted(set(args.k_values))) if args.k_values else (1, 3, 5, 10)

    golden = load_golden_set(args.golden)

    with connect() as conn:
        approved = conn.execute(
            "SELECT count(*) FROM legal_chunks WHERE approval_status = 'APPROVED'"
        ).fetchone()[0]
        pending = conn.execute(
            "SELECT count(*) FROM legal_chunks WHERE approval_status = 'PENDING_REVIEW'"
        ).fetchone()[0]

        if not args.allow_pending and approved == 0 and pending > 0:
            print(
                f"ERROR: legal corpus has {pending} PENDING_REVIEW rows and no "
                "APPROVED rows.\n"
                "       For development evaluation re-run with --allow-pending.\n"
                "       Production retrieval must never take this flag."
            )
            return 1

        if args.allow_pending and pending:
            print(
                f"WARNING: evaluating against {pending} PENDING_REVIEW legal rows "
                "(development only).\n"
            )

        embedder = from_env()
        try:
            report = evaluate_retrieval(
                conn,
                embedder,
                golden,
                args.fixtures,
                modes=modes,
                k_values=k_values,
                approved_only=not args.allow_pending,
            )
        finally:
            embedder.close()

    questions = len(golden.questions) - report.abstentions_excluded
    print(
        f"questions: {questions} graded, {report.abstentions_excluded} abstentions "
        f"excluded; modes: {', '.join(report.modes)}"
    )

    header = (
        f"{'mode':<9} {'track':<8} {'n':>2}  "
        + "  ".join(f"R@{k:<4}" for k in report.k_values)
        + "  MRR"
    )
    print(header)
    print("-" * len(header))
    for row in report.summary():
        recalls = "  ".join(
            f"{row['recall'][k]:<5.2f}" for k in report.k_values
        )
        print(
            f"{row['mode']:<9} {row['track']:<8} {row['count']:>2}  "
            f"{recalls}  {row['mrr']:.3f}"
        )

    max_k = max(report.k_values)
    failures = [outcome for outcome in report.outcomes if not outcome.hit(max_k)]
    if failures:
        print(f"\nmisses at @{max_k}:")
        for outcome in failures:
            print(
                f"  {outcome.question_id:<3} {outcome.mode:<8} "
                f"legal={outcome.legal_rank} "
                f"case={outcome.case_rank} "
                f"clause={outcome.clause_rank}"
            )

    if args.details:
        print("\nall outcomes:")
        for outcome in report.outcomes:
            print(
                f"  {outcome.question_id:<3} {outcome.mode:<8} "
                f"legal={outcome.legal_rank} "
                f"case={outcome.case_rank} "
                f"clause={outcome.clause_rank}"
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
