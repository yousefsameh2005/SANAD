"""Verify the golden set against the real corpora.

Checks that every expected article exists, every expected document exists,
every `must_contain` fact is present in the evidence pool, and every
`must_not_contain` fact is absent from the scope being asked about.

Run after building the corpora:

    python scripts/build_civil_code.py
    python scripts/build_constitution.py
    python scripts/build_arbitration.py
    python scripts/build_case_fixtures.py
    python scripts/check_golden_set.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, Iterable, List
from uuid import UUID

from app.eval.golden_set import GoldenQuestion, GoldenSet, load_golden_set
from app.ingest.case_chunks import CaseChunk, build_case_chunks
from app.shared.schemas.member1 import Member1Output

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_PATH = ROOT / "evals" / "golden_set_v0.json"
PROCESSED_DIR = ROOT / "data" / "processed"
FIXTURES_DIR = ROOT / "fixtures"


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def contains(haystack: str, needle: str) -> bool:
    return normalize(needle) in normalize(haystack)


def load_legal_corpora() -> Dict[str, Dict[int, str]]:
    """Load every ``*_articles.jsonl`` file, grouped by statute id."""
    corpora: Dict[str, Dict[int, str]] = {}
    for path in sorted(PROCESSED_DIR.glob("*_articles.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                record = json.loads(line)
                corpora.setdefault(record["legal_source_id"], {})[
                    record["article_number"]
                ] = record["article_text"]
    return corpora


def load_case(case_key: str) -> tuple[Dict, List[Member1Output], List[CaseChunk]]:
    case_dir = FIXTURES_DIR / case_key
    manifest = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    documents = [
        Member1Output.model_validate(
            json.loads((case_dir / item["path"]).read_text(encoding="utf-8"))
        )
        for item in manifest["documents"]
    ]
    organization_id = UUID(manifest["organization_id"])
    case_id = UUID(manifest["case_id"])
    chunks: List[CaseChunk] = []
    for document in documents:
        chunks.extend(
            build_case_chunks(
                document, organization_id=organization_id, case_id=case_id
            )
        )
    return manifest, documents, chunks


def document_by_name(documents: Iterable[Member1Output]) -> Dict[str, Member1Output]:
    return {document.metadata["source_pdf"]: document for document in documents}


def check_question(
    question: GoldenQuestion,
    legal: Dict[int, str],
    cases: Dict[str, tuple],
    all_legal_text: str = "",
) -> List[str]:
    problems: List[str] = []

    def require(condition: bool, message: str) -> None:
        if not condition:
            problems.append(message)

    # Expected legal articles.
    for number in question.expected.articles:
        if number not in legal:
            problems.append(f"article {number} not found in legal corpus")

    # Expected case documents / clauses.
    case_bundle = cases.get(question.case_key) if question.case_key else None
    if question.case_key and case_bundle is None:
        problems.append(f"case {question.case_key} not found")

    if case_bundle is not None:
        _, documents, chunks = case_bundle
        by_name = document_by_name(documents)
        for filename in question.expected.documents:
            require(filename in by_name, f"document {filename} not found")
        labels = {chunk.clause_label for chunk in chunks}
        for clause in question.expected.clauses:
            require(clause in labels, f"clause {clause} not found in chunks")

    # Legal facts must exist in the declared articles, case facts in the
    # declared documents. Keeping the pools separate prevents a hybrid
    # question from passing because a fact appeared on the wrong track.
    legal_pool = "\n".join(
        legal[number] for number in question.expected.articles if number in legal
    )
    for fact in question.expected.legal_facts:
        require(
            contains(legal_pool, fact),
            f"legal fact missing from articles: {fact!r}",
        )

    case_pool = ""
    if case_bundle is not None:
        by_name = document_by_name(case_bundle[1])
        case_pool = "\n".join(
            by_name[filename].extracted_text
            for filename in question.expected.documents
            if filename in by_name
        )
    for fact in question.expected.case_facts:
        require(
            contains(case_pool, fact),
            f"case fact missing from documents: {fact!r}",
        )

    # Abstention questions: forbidden facts must not exist in scope.
    if question.abstention is not None:
        if question.track == "LEGAL":
            scope = all_legal_text
            label = "legal corpus"
        elif case_bundle is not None:
            _, documents, _ = case_bundle
            scope = "\n".join(document.extracted_text for document in documents)
            label = f"case {question.case_key}"
        else:
            scope = ""
            label = "unknown scope"
        for fact in question.expected.must_not_contain:
            require(
                not contains(scope, fact),
                f"forbidden fact {fact!r} leaked into {label}",
            )

    return problems


def main() -> int:
    if not GOLDEN_PATH.exists():
        raise SystemExit(f"golden set not found: {GOLDEN_PATH}")

    golden: GoldenSet = load_golden_set(GOLDEN_PATH)
    legal_by_source = load_legal_corpora()
    missing_sources = [
        source for source in golden.legal_source_ids if source not in legal_by_source
    ]
    if missing_sources:
        raise SystemExit(
            "legal corpora not built for: "
            + ", ".join(missing_sources)
            + "\nrun: python scripts/build_civil_code.py && "
            "python scripts/build_constitution.py && "
            "python scripts/build_arbitration.py"
        )

    all_legal_text = "\n".join(
        text for corpus in legal_by_source.values() for text in corpus.values()
    )
    cases = {key: load_case(key) for key in golden.fixtures}

    failures = 0
    for question in golden.questions:
        legal = legal_by_source[golden.source_for(question)]
        problems = check_question(question, legal, cases, all_legal_text)
        status = "OK  " if not problems else "FAIL"
        print(f"[{status}] {question.id} ({question.track}) {question.question}")
        for problem in problems:
            print(f"         - {problem}")
        failures += bool(problems)

    print(
        f"\n{len(golden.questions)} questions, "
        f"{len(golden.questions) - failures} ok, {failures} failed"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
