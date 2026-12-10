# Golden set

`golden_set_v0.json` is the first evaluation set: 61 questions (v0.4) across the two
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

Expected output: `61 questions, 61 ok, 0 failed`.

## What is measured where

Retrieval recall and MRR are measured now, before any LLM, with
`scripts/evaluate_retrieval.py`. Answer correctness and citation quality are
measured in Phase 7, once the router and answer layer exist. This file only
defines the questions and their ground truth.

## Answer evaluation

`python scripts/evaluate_answers.py [--model NAME]` runs the real legal answer
pipeline (needs PostgreSQL + Ollama) and grades the generated answers, which
retrieval metrics cannot do. Ten yes/no questions carry `answer_polarity`
(`YES`/`NO`), written by hand from the article text, so a correct citation with
a reversed conclusion counts as a failure.

Baseline (`qwen2.5:3b`, no verification layer, golden v0.3): answered 38/38,
citation hit 38/38, polarity 9/10 (miss: `L30`, the model said YES where
Arbitration Law art. 23 says the clause survives), abstention 4/4,
fact coverage 0.43 (lower bound), ~2 s per answer.

### Verification layer (yes/no answers)

For questions that start with «هل», the pipeline asks the model a second,
minimal question ("answer نعم or لا using only these texts") and compares it with
the stance of the written answer. A disagreement withholds the answer
(`INSUFFICIENT_EVIDENCE`, `LOW_CONFIDENCE`) but still returns the cited
articles. Result with verification on: 10/10 yes/no questions with no wrong
stance, 1 withheld (`L30`), 37/38 answered. The check is tuned on the same ten
questions, so treat 10/10 as an upper bound; it does not cover non-yes/no
answers. Use `--no-verify` to reproduce the baseline.

### Model comparison and decision

| Model (verification on) | yes/no without a wrong stance | answered | latency |
|---|---|---|---|
| `qwen2.5:3b` | 10/10 | 37/38 | ~2 s |
| `qwen2.5:7b` | 9/10 | 36/38 | ~13.5 s |

`7b` repeated the `L30` mistake in both the answer and the verifier, so the
check could not catch it, and it is about seven times slower on this machine
(16 GB RAM, 4 GB GPU). **Decision: stay on `qwen2.5:3b` with verification.**
Re-run `scripts/evaluate_answers.py --model NAME` before changing models.

Re-run after making the «نعم/لا» instruction conditional (only added to «هل»
questions, because the 3b model otherwise prefixed every answer with «نعم»):
10/10 no wrong stance, 2 withheld, 36/38 answered, citation hit 38/38.
Case answers (`app/answer/case.py`) are covered by `tests/test_answer_case.py`;
all five graded case questions cite the expected document, and both
cross-case probes (`C04`, `C07`) abstain without calling the model.

### Hybrid (MIXED) answers

`app/answer/pipeline.py` runs the legal and case tracks independently and
returns one `AnswerPart` each; the top-level `answer` only labels them.
Finding: case words in a mixed question («البائع», «عقد الإيجار») pulled legal
retrieval toward sale/lease articles, so article 157 ranked 10th for `H01` and
not at all for `H02`. `legalize_query` swaps party/object words for neutral
roles (rank 4 for both) and the legal track reads 5 articles instead of 3 when
mixed. With the real `qwen2.5:3b`, the case half of `H01`/`H02` is answered
correctly, while the legal half is withheld: the generator and the second
reading disagree, so the response is `PARTIAL` and the cited articles
(including 157) are still returned. That is the safe outcome, but it means
hybrid answers are not yet useful on the legal side with this model.

### Legal answer quality pass (single-article stance)

Experiments on the yes/no questions (all with `qwen2.5:3b`) showed the model's
stance was unstable when it read three or five articles: it flipped correct
answers (`L23`, `L30`) and the second-reading check flipped with it, so the
"10/10" reported earlier did not survive small prompt changes. Reading only the
best-ranked article for a «هل» question gave the right stance on all ten
original questions, with the generator and the check agreeing on every one.
Retrieved supporting articles are still cited and quoted.

For the legal half of a mixed question the model is not asked for a stance at
all: whether case facts satisfy a rule cannot be decided from the statute, and
in tests the model read the wrong article (129 instead of 157) and answered NO
twice. That part returns the relevant articles with `INSUFFICIENT_EVIDENCE`
(`LOW_CONFIDENCE`), and the case part still answers, so the response is `PARTIAL`.

Result on golden v0.4, verification on: answered 48/48, citation hit 48/48,
yes/no 19/20 without a wrong stance, abstention 4/4, fact coverage 0.48.
Ten of the twenty yes/no questions (`L43`-`L52`) were written after this
design was fixed and score 9/10. The miss, `L44` («does a lease require a known
rent?»), is a **wrong stance that verification did not catch**: both readings
said NO. So the layer reduces, but does not remove, wrong yes/no answers.
