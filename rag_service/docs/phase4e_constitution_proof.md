# Phase 4e — Constitution ingestion and retrieval proof

This record answers one question: **does the retrieval pipeline actually work
on a second, structurally different statute, with verified evidence?**

It covers the 2019 Egyptian Constitution end to end: source identity, text
repairs, article completeness, indexing, golden-set questions, retrieval
ranks, and the commands that reproduce every number.

## 1. Source identity

| Field | Value |
|-------|-------|
| File | `Data/دستور-جمهورية-مصر-العربية-2019 (1).pdf` |
| SHA-256 | `dc649a48b3ba4fa031be9ae12ace567db52ce12240683cc5be82c6dee753d096` |
| PDF pages | 114 |
| `legal_source_id` | `constitution_2019` |
| `source_type` | `CONSTITUTION` |
| `corpus_version` | `1.0.0` |
| `approval_status` | `PENDING_REVIEW` |

The checksum is recorded in `data/processed/constitution_manifest.json`, so a
different PDF can never silently replace this corpus.

## 2. Why the Civil Code path is not enough

Plain text extraction of this PDF is wrong in three independent ways. Each fix
is corpus-specific and deterministic.

| Defect | Symptom | Fix | Where |
|--------|---------|-----|-------|
| Reversed LAM-ALEF ligature | `الأمانة` → `األمانة`, `الإسلام` → `اإلسالم` | swap the synthetic alef (glyph id `-1`) with the following LAM | `app/ingest/ligatures.py` |
| Mirrored RTL digits | `٢٣٨` → `٨٣٢` | reorder RTL runs, then keep each digit run left-to-right | `app/ingest/pdf.py` (`_logical_rtl_chars`) |
| Four heading shapes | missed article boundaries | one spaced-out regex plus sequence validation | `app/ingest/constitution.py` |

Heading shapes seen in the source:

```
( مادة1
)
مادة(
2
)
مادة (٥٧)
مادة)٠٧١(
```

The splitter only accepts a heading whose number continues a strictly
increasing sequence (jump tolerance 6). That rejects body cross-references such
as `مادة 159` while still allowing the normal +1 step. Page furniture
(repeated header, `- 6 -`, tatweel rules, chapter banners) is removed, and the
table of contents after the last article is cut off.

## 3. Extraction result

```
articles written : 254
number range     : 1 .. 254
missing          : []
```

254 is the correct size of the Constitution as amended in 2019: articles
1–247 are the original body, and the new Senate chapter adds 248–254. The
table of contents in the PDF agrees (`الباب السادس 222–247`,
`الباب السابع 248–254`).

Spot checks (exact substrings present in the built JSONL):

| Article | Expected phrase | Present |
|---------|-----------------|---------|
| 1 | `المواطنة وسيادة القانون` | yes |
| 2 | `الإسلام دين الدولة` | yes |
| 2 | `اللغة العربية لغتها الرسمية` | yes |
| 65 | `حرية الفكر والرأى` | yes |
| 140 | `لمدة ست سنوات` | yes |
| 192 | `الرقابة القضائية على دستورية القوانين` | yes |
| 254 | `مجلس الشيوخ` | yes |

The ligature repair is what makes `الإسلام` and `الآثار` searchable at all;
without it the lexical and dense indexes both see the broken `اإلسالم` form.

## 4. Index result

```powershell
python scripts/build_constitution.py
python scripts/index_corpora.py
```

```
legal: embedding 1092 articles from civil_code_131_1948 v1.0.0 ...
legal: IndexStats(inserted=0, updated=1092, deleted=0, total=1092)
legal: embedding 254 articles from constitution_2019 v1.0.0 ...
legal: IndexStats(inserted=254, updated=0, deleted=0, total=254)

verification
  legal: 1346
  legal_missing_embeddings: 0
  legal_wrong_dimension: 0
  case: 21
  case_missing_embeddings: 0
  case_wrong_dimension: 0
```

Reloading is idempotent and scoped: re-running the loader updates the
Constitution's 254 rows without touching the Civil Code's 1,092 rows.

## 5. Golden-set evidence

Five Constitution questions were added (`L06`–`L10`). Each sets its own
`legal_source_id`, so it is graded against `constitution_2019` only.

| ID | Question (short) | Expected article |
|----|------------------|------------------|
| L06 | state religion and official language | 2 |
| L07 | basis of the political system | 1 |
| L08 | freedom of thought and opinion | 65 |
| L09 | presidential term length | 140 |
| L10 | judicial review of constitutionality | 192 |

`python scripts/check_golden_set.py` → `15 questions, 15 ok, 0 failed`.

The checker confirms each expected article exists in the right statute and
contains its `legal_facts`; it also confirms the penal-code abstention facts
are absent from **all** legal corpora.

## 6. Retrieval result

```powershell
python scripts/evaluate_retrieval.py --allow-pending
```

Per-question rank of the expected Constitution article:

| ID | Dense | Lexical | Hybrid |
|----|-------|---------|--------|
| L06 | 1 | 1 | **1** |
| L07 | 1 | 1 | **1** |
| L08 | 2 | 1 | **1** |
| L09 | 1 | 2 | **1** |
| L10 | 1 | 1 | **1** |

Aggregate (13 graded, 2 abstentions excluded):

| Mode | Track | n | R@1 | R@3 | R@5 | R@10 | MRR |
|------|-------|---|-----|-----|-----|------|-----|
| hybrid | LEGAL | 9 | 1.00 | 1.00 | 1.00 | 1.00 | 1.000 |
| hybrid | CASE | 3 | 0.67 | 1.00 | 1.00 | 1.00 | 0.833 |
| hybrid | HYBRID | 1 | 0.00 | 0.00 | 0.00 | 1.00 | 0.111 |

Interpretation:

- every Constitution question is retrieved at **rank 1** by the hybrid
  pipeline, so RRF adds value over either retriever alone on this subset;
- the single @10 miss is the legal half of `H01` in lexical mode; hybrid
  recovers it at rank 9, which is why hybrid is the default;
- no Constitution question leaks to the Civil Code: retrievers are built per
  `legal_source_id`.

## 7. Test evidence

```powershell
python -m pytest
```

`146 passed`.

New regression coverage:

- `tests/test_ligatures.py` — pair and trace repair, genuine hamza untouched,
  digit-run ordering.
- `tests/test_constitution.py` — all heading shapes, sequence rejection,
  furniture removal, index cutoff, built-corpus completeness, ligature spot
  checks, manifest stays `PENDING_REVIEW`.
- `tests/test_golden_set.py` — 15 questions, per-question statute resolution,
  facts checked in the correct corpus.

## 8. Honest limitations

- The source remains `PENDING_REVIEW`; `--allow-pending` is a **development**
  flag. Production retrieval must require `APPROVED`.
- The corpus stores article text, page range, and statute id, but not
  chapter/section titles. Section-level citation is a later enhancement.
- The digit rule targets this PDF's encoding. It is applied only through
  `read_pdf_repaired`, which is not used for the Civil Code.
- Evaluation has 5 Constitution questions. These prove the pipeline, not
  statistical coverage of all legal topics.
