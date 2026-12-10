# SANAD — RAG Service (Member 4)

Implementation workspace for the **Dual RAG** track:

- **Legal RAG** — Egyptian statutes and constitution.
- **Case RAG** — authorized case documents only.
- **Router** — decides CASE / LEGAL / HYBRID / clarification.
- **Hybrid** — two `AnswerPart`s, never one merged string.

The contract source of truth is
`D:\Graduation Project\SANAD_UNIFIED_SCHEMA_v1.0.md`.
`app/shared/` is copied from the archived v1.0 AI core and mirrors Sections 4–11.

## Roadmap (8 phases)

1. **Environment & baseline setup** — done
2. **Legal ingestion pipeline** — done (Civil Code + Constitution + Arbitration)
3. **Case documents ingestion & fixtures** — done
4. **Retrieval engine (dense + BM25 + pgvector)** ← current
5. LangGraph routing & answer composition
6. FastAPI service & endpoints
7. Evaluation & quality metrics
8. Packaging & verification

## Phase 1 — environment setup

### Prerequisites

- Python 3.12
- Docker Desktop (PostgreSQL + pgvector run in a container)
- Ollama running natively on the host

### Start everything

```powershell
cd "D:\Graduation Project\rag_service"
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 1. database (pgvector is enabled automatically on a fresh volume
#    via docker/init/01_enable_vector.sql)
docker compose up -d

# 2. only needed if your volume already existed before the init script
docker exec sanad_rag_db psql -U sanad -d sanad -c "CREATE EXTENSION IF NOT EXISTS vector;"

# 3. models
ollama pull bge-m3
ollama pull qwen2.5:3b

# 4. verify the whole environment in one command
python scripts/check_environment.py
```

Expected final line: `RESULT: environment is ready.`

### Environment variables

Copy `.env.example` to `.env`. The defaults are tuned for local development:

| Variable | Default | Meaning |
|----------|---------|---------|
| `DATABASE_URL` | `postgresql://sanad:sanad_dev_password@localhost:5432/sanad` | pgvector |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | native Ollama |
| `EMBEDDING_MODEL` | `bge-m3` | 1024-dim Arabic/multilingual embeddings |
| `LLM_MODEL` | `qwen2.5:3b` | small dev LLM (4 GB VRAM friendly) |
| `EMBEDDING_DIM` | `1024` | must match the embedding model |

## Phase 2 — legal ingestion (Civil Code)

Build the article corpus from the source PDF:

```powershell
python scripts/build_civil_code.py
```

Outputs:

| File | Purpose |
|------|---------|
| `data/processed/civil_code_articles.jsonl` | one record per article |
| `data/processed/civil_code_manifest.json` | checksum, counts, repealed ranges, approval status |

Current result:

- **1,092 articles** extracted (numbers 1..1149)
- **2 ranges repealed**: 54–80 and 389–417
- **1 article missing from source**: 1022
- source `approval_status = PENDING_REVIEW` (not auto-approved)

Each JSONL record follows the `LegalArticle` contract:

```json
{
  "corpus_type": "LEGAL",
  "legal_source_id": "civil_code_131_1948",
  "source_type": "CIVIL_CODE",
  "law_name": "القانون المدني",
  "law_number": "131",
  "law_year": 1948,
  "corpus_version": "1.0.0",
  "article_number": 1,
  "article_text": "...",
  "page_number": 1,
  "page_end": 1,
  "chunk_id": "civil_code_131_1948:v1.0.0:art-0001"
}
```

### Ingestion quality notes

The source PDF has three encoding/layout defects, all handled in code:

1. **Broken KAF** — one glyph maps to `آ`; repaired in `app/ingest/arabic.py`.
2. **Words split across visual lines** (`لهذ\nه`) — repaired in `app/ingest/reflow.py` using a corpus vocabulary.
3. **Repealed ranges** — detected and recorded in the manifest instead of being reported as missing.

Residual limitation: ~4% of articles may still contain a word that appears only
once and was split in the source; it cannot be recovered without an external
Arabic dictionary.

## Phase 3 — case fixtures and chunking (done)

`fixtures/case_001/` and `fixtures/case_002/` hold synthetic M1 output for two
unrelated disputes (5 documents, 6 pages). Regenerate with:

```powershell
python scripts/build_case_fixtures.py
```

Each file is a full `Member1Output`: document type, pages, normalized bboxes,
block offsets, quality, and warnings. See `fixtures/README.md`.

### Chunking rules (`app/ingest/case_chunks.py`)

- A chunk never crosses a page boundary; a citation always points at one page
  and one bbox.
- `CLAUSE` starts at «البند …» / «المادة …» and captures the clause label.
- `SECTION` starts at a short page heading and absorbs the unmarked preamble.
- `PAGE` is a free block outside a heading or clause (signatures, issuer lines).
- Units longer than 700 characters are split at block boundaries.

Case/org/version metadata is **injected by the caller**, never read from the
document: M1 output does not carry `organization_id` or `case_id`.

`filter_authorized_chunks(chunks, RetrievalAuthFilter)` is mandatory before
retrieval and raises when only a `case_id` is supplied. `case_001` and
`case_002` share the same organization on purpose, so isolation must come from
the case and authorized-version checks.

```powershell
python scripts/inspect_case_chunks.py
```

### Golden set

`evals/golden_set_v0.json` holds 71 questions (v0.5): 62 `LEGAL`, 7 `CASE`, 2
`HYBRID`, including six abstention cases (`NO_LEGAL_SOURCE`,
`NOT_IN_CASE_DOCUMENTS`). Facts are split into `legal_facts` and `case_facts`
so a hybrid answer is graded per track. See `evals/README.md`.

```powershell
python scripts/check_golden_set.py
```

Expected: `71 questions, 71 ok, 0 failed`.

## Phase 4 — retrieval engine (in progress)

### Storage schema

Two tables, not one:

| Table | Scope | Mandatory filter |
|-------|-------|------------------|
| `legal_chunks` | statutes | approved `legal_source_id` + `corpus_version` |
| `case_chunks` | case documents | `organization_id` + `case_id` + authorized `version_id` list |

Separate tables make a cross-corpus leak require naming the wrong table on
purpose. `case_chunks` also stores `start_char`/`end_char`/`bbox` so a citation
can highlight the exact page region.

Both tables have `embedding vector(1024)` (dimension comes from
`EMBEDDING_DIM`), an HNSW cosine index for dense search, and a generated
`content_tsv` GIN index for lexical search.

```powershell
python scripts/init_db.py
```

Expected: `schema ready (embedding dimension: 1024)`.

### Embedding client

`app/embed/ollama.py` wraps Ollama's `/api/embed` for `bge-m3`:

- **batching** (`batch_size=16`, duplicates collapsed to one request per call);
- **dimension validation** on every returned vector, so a wrong model cannot
  reach the database;
- **retry** with exponential backoff on 429/5xx/transport errors, no retry on
  other 4xx;
- **disk cache** keyed by `model + dimension + text` under `data/cache/`
  (`EMBEDDING_CACHE_DIR`). Derived data, safe to delete.

```python
from app.embed.ollama import from_env

embedder = from_env()
vector = embedder.embed_query("ما مدة التقادم؟")   # -> 1024 floats
```

### Corpus load

`app/store/indexer.py` loads all four corpora:

- **legal / Civil Code**: 1,092 articles from `data/processed/civil_code_articles.jsonl`;
- **legal / Constitution**: 254 articles from `data/processed/constitution_articles.jsonl`;
- **legal / Arbitration**: 58 articles from `data/processed/arbitration_articles.jsonl`;
- **case**: 15 chunks from `case_001` + 6 from `case_002`;
- stores `approval_status` (currently `PENDING_REVIEW`) on every legal row;
- upserts on `chunk_id` and deletes stale rows **inside the same scope only**
  (one statute edition, or one organization+case);
- does not commit: the CLI wraps the whole load in one transaction.

Each statute is a separate scope, so reloading the Constitution never deletes
Civil Code rows (and vice versa).

```powershell
python scripts/index_corpora.py
```

Expected first run (legal + constitution + arbitration + case):

```
legal: IndexStats(inserted=1092, updated=0, deleted=0, total=1092)
legal: IndexStats(inserted=254, updated=0, deleted=0, total=254)
legal: IndexStats(inserted=58, updated=0, deleted=0, total=58)
case:  IndexStats(inserted=21, updated=0, deleted=0, total=21)
legal_missing_embeddings: 0
case_missing_embeddings: 0
```

Current total after all four corpora: **1,404 legal chunks + 21 case chunks**.

Re-running is idempotent (`inserted=0, updated=...`). Because the legal corpus
is still `PENDING_REVIEW`, the command prints a warning; retrieval must opt in
to unapproved sources explicitly, and production must require `APPROVED`.

### Retrieval engine (dense + BM25 + Reciprocal Rank Fusion)

`app/retrieval/search.py` provides separate retrievers for both corpora:

- **Dense retrieval**: pgvector cosine similarity via `bge-m3`. Finds conceptual matches and paraphrases.
- **Lexical retrieval**: in-memory BM25 (`rank-bm25`) over Arabic-normalized tokens. Captures exact numbers, legal terminology, and clause headings.
- **Hybrid fusion**: Reciprocal Rank Fusion (RRF with $k=60$). Ranks are fused score-agnostically without needing to calibrate cosine and BM25 ranges.
- **Source isolation**: a legal retriever is built per `legal_source_id`, so a Constitution question cannot be answered from the Civil Code.
- **Security isolation**: Case search strictly filters by `organization_id`, `case_id`, and `authorized_version_ids` in SQL **before** results reach Python or lexical indices.

Evaluate retrieval quality directly against the golden set before LLM generation:

```powershell
python scripts/evaluate_retrieval.py --allow-pending
```

Golden set retrieval evaluation results, v0.4 (55 graded, 6 abstentions excluded):

| Mode | Track | n | R@1 | R@3 | R@5 | R@10 | MRR |
|------|-------|---|-----|-----|-----|------|-----|
| dense | LEGAL | 48 | 0.90 | 1.00 | 1.00 | 1.00 | 0.948 |
| dense | CASE | 5 | 0.60 | 1.00 | 1.00 | 1.00 | 0.800 |
| dense | HYBRID | 2 | 0.00 | 0.00 | 0.00 | 0.50 | 0.083 |
| lexical | LEGAL | 48 | 0.71 | 0.85 | 0.90 | 0.94 | 0.794 |
| lexical | CASE | 5 | 0.80 | 1.00 | 1.00 | 1.00 | 0.900 |
| lexical | HYBRID | 2 | 0.00 | 0.00 | 0.00 | 0.00 | 0.000 |
| hybrid | LEGAL | 48 | 0.92 | 0.98 | 1.00 | 1.00 | 0.949 |
| hybrid | CASE | 5 | 0.80 | 1.00 | 1.00 | 1.00 | 0.900 |
| hybrid | HYBRID | 2 | 0.00 | 0.00 | 0.00 | 0.50 | 0.056 |

The earlier 20-question set scored hybrid LEGAL R@1 = 1.00; the larger set
shows 0.92, so that number was optimistic. Known weak spots: the case half of
`H02` is missed at @10 in every mode, and lexical misses `L19`, `L28`, `L29`.

Historical note (v0.1, 18 graded): every Constitution (`L06`-`L10`) and
Arbitration (`L11`-`L15`) question was found at rank 1 by hybrid. 
See
`docs/phase4e_constitution_proof.md` and `docs/phase4f_arbitration_proof.md`
for the full verification records.

### Constitution ingestion (Phase 4e)

The 2019 Constitution PDF is not readable by the Civil Code path. It has three
defects, each handled by a corpus-specific, deterministic repair:

| Defect | Symptom | Fix |
|--------|---------|-----|
| Reversed LAM-ALEF ligature | `الأمانة` extracts as `األمانة` | `app/ingest/ligatures.py` swaps glyph-id `-1` alef with the following LAM |
| Mirrored RTL digits | `٢٣٨` arrives as `٨٣٢` | `read_pdf_repaired` reorders RTL runs but keeps digit runs left-to-right |
| Mixed heading shapes | `( مادة1\n)`, `مادة(\n2\n)`, `مادة (٥٧)`, `مادة)٠٧١(` | one spaced-out regex + sequence validation |

```powershell
python scripts/build_constitution.py
```

Expected:

```
articles written : 254
number range     : 1 .. 254
missing          : []
```

The manifest records the checksum, page count, repair flags, and keeps the
source `PENDING_REVIEW`. No article is invented: the splitter only accepts
headings that continue a strictly increasing sequence (up to a small jump
tolerance), and the table of contents after the last article is cut off.

### Arbitration ingestion (Phase 4f)

The Arbitration Law PDF is 37 pages and stores its text layer in Arabic
presentation forms. Four defects are repaired deterministically:

| Defect | Symptom | Fix |
|--------|---------|-----|
| Presentation forms | `ﻣﺎدة` | NFKC in `normalize_arabic` |
| Broken KAF glyph | `آان` instead of `كان` | `fix_kaf=True` |
| Visual-order digits | `مادة (21)` is article 12; `٤٩٩١` is 1994 | flip Arabic-Indic runs before normalization |
| Split heading word | `ما (31) دة` | a second heading regex for the split form |

The PDF also contains a table of contents before article 1 and amendment laws
after article 58. Both are excluded: article bodies begin at the first real
heading, and the text is cut at the amendment-law preamble. The splitter only
accepts headings that continue the 1..58 sequence.

```powershell
python scripts/build_arbitration.py
```

Expected:

```
articles written : 58
number range     : 1 .. 58
missing          : []
```

Spot checks: article 12 contains `مكتوبا`/`باطلا`, article 13 contains
`عدم قبول الدعوى`, article 31 contains `ترسل صورة`, and article 55 contains
`حجية الأمر المقضي`. The manifest keeps the source `PENDING_REVIEW`.

### Evidence Law — deferred with a recorded defect

`Data/قانون الإثبات رقم 25 لسنة 1968.pdf` was inspected but **not ingested**:
the text layer is visual-order (character-reversed) and lossy, and the PDF is a
partial copy (71 of 134 articles). Building a corpus from it would produce
misleading citations, so Evidence ingestion waits for a clean source or an OCR
pass. This is a source-quality decision, not a pipeline limitation.

### Golden set

`evals/golden_set_v0.json` had 20 questions in v0.1 (now 45, see above): 5 Civil Code, 5 Constitution,
5 Arbitration, 4 case, and 1 hybrid. Each statute-specific question sets
`legal_source_id`, so it is graded against that statute only.

Next in this phase: Phase 5 (LangGraph router + answering) once the retrieval
proof is accepted.

## What exists now

```
rag_service/
├── app/
│   ├── __init__.py
│   ├── eval/
│   │   ├── golden_set.py    # golden-set contract + loader
│   │   └── recall.py        # recall@K and MRR accounting
│   ├── embed/
│   │   ├── __init__.py
│   │   └── ollama.py        # bge-m3 client: batch + retry + cache
│   ├── ingest/
│   │   ├── __init__.py
│   │   ├── arabic.py        # KAF repair + Arabic normalization
│   │   ├── pdf.py           # PDF reader with page tracking + trace repair
│   │   ├── ligatures.py     # reversed LAM-ALEF ligature fix
│   │   ├── articles.py      # heading detection + sequence validation
│   │   ├── numbering.py     # shared sequence-number resolver (visual digits)
│   │   ├── constitution.py  # Constitution headings, digits, furniture, index
│   │   ├── arbitration.py   # Arbitration headings, digits, TOC/appendix cutoff
│   │   ├── corpus.py        # JSONL article record contract
│   │   ├── case_chunks.py   # page/clause/section chunks + auth filter
│   │   └── reflow.py        # mid-word line repair
│   ├── retrieval/
│   │   ├── __init__.py
│   │   └── search.py        # dense + BM25 + RRF retrievers
│   ├── shared/              # contracts (enums + pydantic schemas)
│   └── store/
│       ├── __init__.py
│       ├── db.py            # connection + schema bootstrap
│       ├── indexer.py       # idempotent corpus load into pgvector
│       └── schema.sql       # legal_chunks + case_chunks DDL
├── evals/
│   ├── README.md
│   └── golden_set_v0.json   # 61 questions with ground truth
├── docs/
│   ├── phase4e_constitution_proof.md
│   └── phase4f_arbitration_proof.md
├── fixtures/
│   ├── README.md
│   ├── case_001/            # synthetic M1 output (sale dispute)
│   └── case_002/            # synthetic M1 output (lease dispute)
├── scripts/
│   ├── check_environment.py     # Phase 1 one-shot checker
│   ├── build_civil_code.py      # Phase 2 build
│   ├── build_constitution.py    # Phase 4e build
│   ├── build_arbitration.py     # Phase 4f build
│   ├── build_case_fixtures.py   # Phase 3 fixtures
│   ├── inspect_case_chunks.py   # Phase 3 diagnostic
│   ├── check_golden_set.py      # Phase 3/4e golden-set check
│   ├── init_db.py               # Phase 4 schema bootstrap
│   ├── index_corpora.py         # Phase 4 corpus load
│   ├── evaluate_retrieval.py    # Phase 4 retrieval recall & MRR evaluation
│   └── ...                      # exploration / diagnostics
├── tests/
│   ├── test_contracts_smoke.py
│   ├── test_arabic_normalization.py
│   ├── test_article_splitter.py
│   ├── test_ligatures.py
│   ├── test_constitution.py
│   ├── test_numbering.py
│   ├── test_arbitration.py
│   ├── test_corpus_records.py
│   ├── test_case_fixtures.py
│   ├── test_case_chunks.py
│   ├── test_golden_set.py
│   ├── test_embed_ollama.py
│   ├── test_store_schema.py
│   ├── test_indexer.py
│   ├── test_reflow.py
│   ├── test_retrieval.py
│   └── test_recall_eval.py
├── docker-compose.yml       # PostgreSQL 16 + pgvector
├── requirements.txt
├── .env.example
├── pytest.ini
└── .gitignore
```

## Tests

```powershell
python -m pytest
```

Expected: 334 passing tests (PostgreSQL and live Ollama tests skip
automatically when those services are not running).

Strict mode: set `REQUIRE_SERVICES=1` to turn every skipped test into a
failure (use it in CI and before merging, so a stopped database cannot look green):

```powershell
$env:REQUIRE_SERVICES="1"; python -m pytest
```

## Try it yourself

```powershell
python scripts/ask.py "ما تعريف عقد البيع؟"
python scripts/ask.py "ما تاريخ استحقاق المبلغ المتبقي؟" --case case_001
python scripts/ask.py "ما أساس فسخ البائع للعقد وماذا ينص العقد؟" --case case_001 --mode HYBRID
python scripts/ask.py "ما تاريخ استحقاق المبلغ المتبقي؟" --case case_001 --other-case-docs   # must refuse
```

(Run from `rag_service/` with `PYTHONPATH=.`; needs the database and Ollama running.)

## Run with Docker

```powershell
.\scripts\run_dev.ps1 -AllowPending
```

Starts PostgreSQL + the API container (port 8000) after checking Ollama and the
two models. Details and limits: `docs/phase6_api.md`.

## What is deliberately NOT here yet

- Evidence Law ingestion — deferred until a clean source or OCR pass (the
  supplied PDF is visual-order, lossy, and partial)
- LangChain / LangGraph (Phase 5)
- Real signature verification, audit events and rate limiting for the API (see `docs/phase6_api.md`)
- retrieval and answer metrics (Phase 7)

They are added one step at a time, each with its own test.

## Known retrieval pitfall: filtered HNSW queries

pgvector applies `WHERE` after the HNSW scan, which examines only
`hnsw.ef_search` candidates (default 40). A filter matching a small share of the
table (one statute, one case) could return fewer than k rows or none. Dense
queries now set `hnsw.ef_search = 1000` first, and
`test_dense_legal_with_a_tiny_source_still_returns_k` guards it.

### Answer evaluation on golden v0.5 (qwen2.5:3b, verification on)
58 graded: answered 58/58, citation hit 58/58, abstention 4/4, polarity 24/25 (no wrong
stance except L44), fact coverage 0.46 (lower bound), latency 3.8s. The ten questions
added in v0.5 (L53-L62, written after the pipeline was frozen, facts verbatim from the
article) were all answered with the right article cited, and all 5 yes/no among them
got the right stance. This is a small sample, not proof of accuracy.
