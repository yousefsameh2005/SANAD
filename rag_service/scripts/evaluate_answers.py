"""Answer-level evaluation on the LEGAL golden questions (Phase 7 seed).

Retrieval metrics cannot see a correct citation with a reversed conclusion.
This script runs the real answer pipeline and reports:

* answered      non-abstention questions that produced an ANSWERED part
* citation hit  expected article is among the cited articles
* polarity      yes/no stance of the answer matches ``answer_polarity``
* fact coverage fraction of ``legal_facts`` found in the generated text
                (informational: paraphrase makes it a lower bound)
* abstention    abstention questions refused with the right code

Usage:  python scripts/evaluate_answers.py [--model qwen2.5:3b] [--verify]
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.answer.citations import load_source_infos  # noqa: E402
from app.answer.legal import LegalConfig, answer_legal  # noqa: E402
from app.answer.verify import polarity_of  # noqa: E402
from app.embed.ollama import from_env  # noqa: E402
from app.eval.golden_set import load_golden_set  # noqa: E402
from app.llm.chat import OllamaChat  # noqa: E402
from app.routing.router import route  # noqa: E402
from app.shared.enums.statuses import AnswerPartStatus, AssistantMode  # noqa: E402
from app.store.db import connect  # noqa: E402


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    ap.add_argument("--no-verify", action="store_true", help="disable the yes/no verification layer")
    args = ap.parse_args()

    golden = load_golden_set(ROOT / "evals" / "golden_set_v0.json")
    infos = load_source_infos(ROOT / "data" / "processed")
    conn, embedder = connect(), from_env()
    chat = OllamaChat.from_env()
    if args.model:
        chat.model = args.model
    config = LegalConfig(approved_only=False, verify=not args.no_verify)

    rows, abst_total, abst_ok, times = [], 0, 0, []
    for q in golden.questions:
        if q.track != "LEGAL":
            continue
        decision = route(q.question, AssistantMode.AUTO, False)
        source_ids = decision.source_ids or [golden.source_for(q)]
        if q.abstention:
            abst_total += 1
            if decision.abstention_code is not None:
                abst_ok += decision.abstention_code == q.abstention
                continue
        t0 = time.perf_counter()
        part = answer_legal(conn, embedder, chat, infos, q.question,
                            source_ids=[golden.source_for(q)], config=config)
        times.append(time.perf_counter() - t0)
        if q.abstention:
            abst_ok += part.abstention_code == q.abstention
            continue
        cited = {c.article_number for c in part.citations.legal_citations}
        answered = part.status == AnswerPartStatus.ANSWERED
        facts = q.expected.legal_facts
        covered = (sum(_squash(f) in _squash(part.answer) for f in facts) / len(facts)) if facts else None
        pol = q.expected.answer_polarity
        rows.append({
            "id": q.id, "answered": answered,
            "cite": str(q.expected.articles[0]) in cited,
            # A refusal on a yes/no question is safe; only a wrong stance is an error.
            "polarity": None if not pol else (part.status != AnswerPartStatus.ANSWERED or polarity_of(part.answer) == pol),
            "abstained_yn": bool(pol) and part.status == AnswerPartStatus.INSUFFICIENT_EVIDENCE,
            "got": polarity_of(part.answer) if pol else "", "facts": covered,
        })

    n = len(rows)
    pol_rows = [r for r in rows if r["polarity"] is not None]
    fact_rows = [r["facts"] for r in rows if r["facts"] is not None]
    print(f"model: {chat.model}   verify: {not args.no_verify}   questions graded: {n}")
    print(f"answered        {sum(r['answered'] for r in rows)}/{n}")
    print(f"citation hit    {sum(r['cite'] for r in rows)}/{n}")
    print(f"polarity        {sum(r['polarity'] for r in pol_rows)}/{len(pol_rows)} no wrong stance "
          f"({sum(r['abstained_yn'] for r in pol_rows)} withheld by verification)")
    print(f"fact coverage   {sum(fact_rows) / len(fact_rows):.2f} (lower bound)")
    print(f"abstention      {abst_ok}/{abst_total}")
    print(f"avg latency     {sum(times) / max(len(times), 1):.1f}s")
    for r in pol_rows:
        if not r["polarity"]:
            print(f"  polarity miss: {r['id']} got {r['got']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
