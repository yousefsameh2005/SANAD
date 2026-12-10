# Case RAG fixtures

Synthetic case documents used while M1/M2/M3 contracts are still being
implemented. Everything here is fictional.

## `case_001`

A property-sale dispute: a seller (a real-estate company) demands the unpaid
balance of a flat's price from the buyer, after an official notice.

| Document | Type | Pages | Quality |
|----------|------|-------|---------|
| `sale_contract.pdf` | `SALE_CONTRACT` | 2 | 0.95 |
| `official_notice.pdf` | `OFFICIAL_NOTICE` | 1 | 0.94 |
| `power_of_attorney.pdf` | `POWER_OF_ATTORNEY` | 1 | 0.92 |
| `national_id.pdf` | `NATIONAL_ID` | 1 | 0.68 (low quality, `OCR_LOW_QUALITY`) |

Files:

```
case_001/
├── case.json                     case, parties, and document manifest
└── m1_output/
    ├── sale_contract.pdf.json
    ├── official_notice.pdf.json
    ├── power_of_attorney.pdf.json
    └── national_id.pdf.json
```

Each `m1_output/*.json` is a **`Member1Output`** contract object: classified
document type, pages with normalized bboxes, text blocks with character
offsets, quality score, and warnings. `chunks` is deliberately empty — Case
RAG builds its own page/clause/section chunks.

## Why a generator

`scripts/build_case_fixtures.py` produces these files. It exists because
normalized bounding boxes and character offsets must agree with each other;
hand-editing JSON breaks that silently. The generator validates every object
against the contract before writing.

Regeneration is deterministic: document/version/run ids and even
`correlation_id` values are derived from stable names, so the SHA-256 of each
file does not change between runs.

```powershell
python scripts/build_case_fixtures.py
```

## Adding a case

Add a content function to the generator that takes `case_key`, returns a
`Member1Output` (use `build_document`), then call `write_case(...)` from
`main()`. Never hand-edit the generated JSON.

## Tests

`tests/test_case_fixtures.py` checks that:

- every file re-validates as `Member1Output`;
- `page_texts` and `extracted_text` align with `pages`;
- each block's offsets slice exactly its own text;
- blocks do not overlap and bboxes stay inside the page;
- the manifest ids match the document ids;
- cross-document facts are consistent (same price, date, national ID).

## `case_002`

A commercial-lease dispute, deliberately unrelated to `case_001`: different
case, different court, different parties, different property.

| Document | Type | Pages | Quality |
|----------|------|-------|---------|
| `lease_contract.pdf` | `LEASE_CONTRACT` | 1 | 0.90 |

It **shares `organization_id` with `case_001`** so the isolation test cannot
pass on the organization check alone. Access must be blocked by `case_id` and
by the authorized-version list.

## Known gaps

- No scanned-page image is included; the fixture models the OCR *output*, not
  the input file. That is enough for retrieval and citation work.
- Only four of the six legal document types are covered. `JUDGMENT` and
  `UNKNOWN` will be added when a test actually needs them.
