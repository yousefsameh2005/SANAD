# Golden set

`golden_set_v0.json` is the first evaluation set: 45 questions (v0.2) across the two
tracks, including refusal cases.

| Track | Count | Purpose |
|-------|-------|---------|
| `LEGAL` | 15 | Civil Code (5) + Constitution (5) + Arbitration (5) |
| `CASE` | 4 | Case retrieval + case isolation |
| `HYBRID` | 1 | Both tracks in one answer |

A LEGAL question is graded against a single statute. By default that is the
set-level `legal_source_id` (the Civil Code); a question may override it with
its own `legal_source_id`, as the Constitution and Arbitration questions do.
Scoping matters: without it, a Constitution question could be answered from the
Civil Code and the metric would not notice.

Two questions expect an abstention:

- `L05` — penal-code question, outside the legal corpus → `NO_LEGAL_SOURCE`.
- `C04` — a `case_002` fact asked inside `case_001` → `NOT_IN_CASE_DOCUMENTS`.

## Question format

```json
{
  "id": "H01",
  "track": "HYBRID",
  "case_key": "case_001",
  "legal_source_id": null,
  "question": "...",
  "expected": {
    "articles": [157],
    "documents": ["sale_contract.pdf"],
    "clauses": ["البند الخامس"],
    "legal_facts": ["بفسخه"],
    "case_facts": ["مفسوخاً"],
    "must_not_contain": []
  },
  "abstention": null
}
```

`legal_source_id` is optional. When present it must name the statute the
question is graded against; it is only meaningful on `LEGAL` questions.

Facts are split per side on purpose. A hybrid question is graded on both
tracks; a legal fact found only in the case document does not count.

An abstention question must not declare evidence. If it did, the metric could
not tell a correct refusal from a lucky retrieval.

## Validate the set

```powershell
python scripts/build_civil_code.py        # if data/ is empty
python scripts/build_constitution.py      # if data/ is empty
python scripts/build_arbitration.py       # if data/ is empty
python scripts/build_case_fixtures.py     # if fixtures/ is empty
python scripts/check_golden_set.py
```

The checker verifies that:

- every question's statute has a built corpus;
- every expected article exists and contains its `legal_facts`;
- every expected document exists and contains its `case_facts`;
- every expected clause label appears in the built chunks;
- forbidden facts are absent from the scope being asked about.

Expected output: `45 questions, 45 ok, 0 failed`.

## What is measured where

Retrieval recall and MRR are measured now, before any LLM, with
`scripts/evaluate_retrieval.py`. Answer correctness and citation quality are
measured in Phase 7, once the router and answer layer exist. This file only
defines the questions and their ground truth.
