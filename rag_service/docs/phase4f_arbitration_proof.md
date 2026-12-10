# Phase 4f — Arbitration Law ingestion and retrieval proof

This record answers one question: **can the pipeline ingest a third real
statute whose text layer is encoded differently again, with verified evidence?**

It covers the Egyptian Arbitration Law (Law 27/1994) end to end: source
identity, text repairs, article completeness, indexing, golden-set questions,
retrieval ranks, and the commands that reproduce every number. It also records
why Evidence Law ingestion was deliberately deferred.

## 1. Source identity

| Field | Value |
|-------|-------|
| File | `Data/قانون التحكيم ف المواد المدنية والتجارية.pdf` |
| SHA-256 | `00987b22c3044a5015ec89c5f644d1ba3af19ee0a24780f2de87a87a19ef5527` |
| PDF pages | 37 |
| `legal_source_id` | `arbitration_law_27_1994` |
| `source_type` | `OTHER_STATUTE` |
| `corpus_version` | `1.0.0` |
| `approval_status` | `PENDING_REVIEW` |

The checksum is recorded in `data/processed/arbitration_manifest.json`, so a
different PDF cannot silently replace this corpus.

## 2. Why the earlier paths are not enough

The PDF combines defects from both earlier sources, plus one new one.

| Defect | Symptom | Fix | Where |
|--------|---------|-----|-------|
| Presentation forms | `ﻣﺎدة` instead of `مادة` | NFKC normalization | `app/ingest/arabic.py` |
| Broken KAF glyph | `آان` instead of `كان` | `fix_kaf=True` | `app/ingest/arabic.py` |
| Visual-order digits | `مادة (21)` is article 12; `٤٩٩١` is 1994 | flip Arabic-Indic runs before NFKC | `app/ingest/arbitration.py` |
| Split heading word | `ما (31) دة` | second heading regex | `app/ingest/arbitration.py` |
| Mirrored brackets | `مادة 4) (`, `مادة 55 )\n(` | tolerant bracket pattern | `app/ingest/arbitration.py` |
| TOC and amendment appendix | navigation + later laws | start at article 1, cut at amendment preamble | `app/ingest/arbitration.py` |

Heading shapes seen in the source:

```
مادة
(1)

مادة
4) (

ما
( 31 ) دة

مادة
55 )
(
```

The digit fix is the important one. The PDF prints every Arabic-context number
in visual order:

| Printed | Actual |
|---------|--------|
| `مادة (21)` | article 12 |
| `مادة (01)` | article 10 |
| `مادة (31)` | article 13 |
| `٤٩٩١` | 1994 |
| `الطعن رقم ٢٩ لسنة ١٢ ق` | challenge 92 of year 21 |

The reader flips Arabic-Indic digit runs **before** normalization. ASCII digit
runs in Latin context (phone numbers, URLs) are untouched. Heading numbers get
a second safety net: `resolve_sequence_number` tries the raw value and its
reversal, and accepts only the one that continues the 1..58 sequence.

## 3. Extraction result

```
articles written : 58
number range     : 1 .. 58
missing          : []
```

The PDF contains the table of contents before article 1 and three amendment
instruments after article 58. Only the law itself is emitted: article bodies
begin at the first real heading, and the text is cut at the amendment preamble
`بتعديل بعض أحكام قانون التحكيم`. The splitter never invents an article; it
emits only headings present in the source.

Spot checks (exact substrings present in the built JSONL):

| Article | Expected phrase | Present |
|---------|-----------------|---------|
| 12 | `مكتوبا` / `باطلا` | yes |
| 13 | `عدم قبول الدعوى` | yes |
| 20 | `إنهاء مهمته` | yes |
| 31 | `ترسل صورة` | yes |
| 55 | `حجية الأمر المقضي` | yes |

## 4. Index result

```powershell
python scripts/build_arbitration.py
python scripts/index_corpora.py
```

```
legal: embedding 58 articles from arbitration_law_27_1994 v1.0.0 ...
legal: IndexStats(inserted=58, updated=0, deleted=0, total=58)

verification
  legal: 1404
  legal_missing_embeddings: 0
  legal_wrong_dimension: 0
  case: 21
  case_missing_embeddings: 0
  case_wrong_dimension: 0
```

1,404 = 1,092 Civil Code + 254 Constitution + 58 Arbitration. Reloading is
idempotent and scoped: re-running the loader updates only this statute's rows.

## 5. Golden-set evidence

Five Arbitration questions were added (`L11`–`L15`). Each sets its own
`legal_source_id`, so it is graded against `arbitration_law_27_1994` only.

| ID | Question (short) | Expected article |
|----|------------------|------------------|
| L11 | written form of the arbitration agreement | 12 |
| L12 | court dismisses a case covered by an arbitration agreement | 13 |
| L13 | termination of the arbitrator's mandate | 20 |
| L14 | documents sent to the other party | 31 |
| L15 | authority of arbitral awards | 55 |

`python scripts/check_golden_set.py` → `20 questions, 20 ok, 0 failed`.

## 6. Retrieval result

```powershell
python scripts/evaluate_retrieval.py --allow-pending
```

Per-question rank of the expected Arbitration article:

| ID | Dense | Lexical | Hybrid |
|----|-------|---------|--------|
| L11 | 1 | 3 | **1** |
| L12 | 1 | 1 | **1** |
| L13 | 1 | 1 | **1** |
| L14 | 1 | 1 | **1** |
| L15 | 1 | 1 | **1** |

Aggregate (18 graded, 2 abstentions excluded):

| Mode | Track | n | R@1 | R@3 | R@5 | R@10 | MRR |
|------|-------|---|-----|-----|-----|------|-----|
| dense | LEGAL | 14 | 0.93 | 1.00 | 1.00 | 1.00 | 0.964 |
| lexical | LEGAL | 14 | 0.86 | 1.00 | 1.00 | 1.00 | 0.917 |
| hybrid | LEGAL | 14 | **1.00** | 1.00 | 1.00 | 1.00 | **1.000** |
| hybrid | CASE | 3 | 0.67 | 1.00 | 1.00 | 1.00 | 0.833 |
| hybrid | HYBRID | 1 | 0.00 | 0.00 | 0.00 | 1.00 | 0.111 |

Interpretation:

- every Arbitration question is retrieved at **rank 1** by the hybrid
  pipeline; dense and lexical are each weaker on their own;
- the single @10 miss is still the legal half of `H01` in lexical mode, not an
  Arbitration question; hybrid recovers it at rank 9;
- no Arbitration question leaks to the Civil Code or the Constitution:
  retrievers are built per `legal_source_id`.

## 7. Evidence Law — deferred with a recorded defect

`Data/قانون الإثبات رقم 25 لسنة 1968.pdf` was inspected but is **not**
ingested:

- the text layer is stored in visual character order (`ةيرصملا` for
  `المصرية`), so every word would need a line-level reconstruction;
- the extraction is lossy (`الإثبات` → `الثبات`, `الالتزام` → `اللتزام`);
- the supplied PDF is partial: 71 articles of the 134-article law.

Building a corpus from it would create plausible-looking but wrong citations.
The correct next step is a clean source or an OCR pass, followed by the same
article-level verification used here. This is a source-quality decision, not a
pipeline limitation.

## 8. Test evidence

```powershell
python -m pytest
```

`162 passed`.

New regression coverage:

- `tests/test_numbering.py` — sequence acceptance/rejection, visual-digit
  reversal, raw-vs-reversed preference, range limits.
- `tests/test_arbitration.py` — Arabic-Indic digit flipping (and ASCII
  immunity), furniture removal, all heading shapes, reversed two-digit
  headings, amendment-appendix cutoff, built-corpus completeness, spot-check
  facts, manifest stays `PENDING_REVIEW`.
- `tests/test_golden_set.py` — 20 questions, per-question statute resolution
  across three statutes, facts checked in the correct corpus.

## 9. Honest limitations

- The source remains `PENDING_REVIEW`; `--allow-pending` is a **development**
  flag. Production retrieval must require `APPROVED`.
- The text still contains a few mid-word line splits (`يجري` → `يجر ي`) that
  the corpus vocabulary could not repair. They are visible but do not block
  retrieval.
- The article body does not include chapter/section titles; section-level
  citation is a later enhancement.
- Evaluation has 5 Arbitration questions. These prove the pipeline, not
  statistical coverage of the whole statute.
