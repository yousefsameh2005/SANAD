# Phase 6 — HTTP API

Run (development, corpora are `PENDING_REVIEW`):

```powershell
$env:ALLOW_PENDING_SOURCES="1"; $env:PYTHONPATH="."
python -m uvicorn app.api.main:app --port 8077
```

| Method | Path | Body → Response |
|---|---|---|
| GET | `/v1/health` | status, database, Ollama, chunk counts, auth/source mode (200 or 503) |
| POST | `/v1/assistant/query` | `AssistantRequest` → `AssistantResponse` |
| POST | `/v1/retrieval/legal` | `RetrievalRequest` → `RetrievalResponse` |
| POST | `/v1/retrieval/case` | `RetrievalRequest` → `RetrievalResponse` |

Paths are a proposal: the contract (§7, §18) fixes the payloads, not the AI
service URLs. Confirm them with the backend owner.

## Behaviour

* A refusal is **HTTP 200** with `status`/`abstention_code`, not an error.
* Failures use one envelope, `{"error": {code, message, details, retryable}}`:
  422 `VALIDATION_ERROR` (never echoes the submitted text), 401
  `AUTH_CONTEXT_EXPIRED` / `UNAUTHORIZED_ACCESS`, 403 `CASE_ACCESS_DENIED` /
  `RETRIEVAL_FILTER_EMPTY`, 503 `DATABASE_ERROR` / `MODEL_UNAVAILABLE`
  (`retryable: true`), 500 `INTERNAL_ERROR`.
* `X-Correlation-Id` is echoed on every response.
* Production reads **APPROVED** legal sources only; with every source still
  `PENDING_REVIEW` the assistant refuses legal questions until
  `ALLOW_PENDING_SOURCES=1` (development) or an approval workflow exists.

## Not done / open (be explicit)

1. **`AuthContext.signature` is verified only if `SANAD_AUTH_PUBLIC_KEY` is set**
   (Ed25519, `docs/auth_signature.md`). The signed bytes are this service's proposal and
   are not yet agreed or tested against the backend. Without the key the API only checks
   expiry, case membership and the authorized-version list (`UNVERIFIED_DEV_ONLY` in
   `/v1/health`). `SANAD_SERVICE_TOKEN` protects the service itself; unset means open.
2. **Document names** are now stored at ingest (`metadata["document_name"]`); chunks
   without it fall back to the document type.
3. `INTERNAL_ERROR` is not in contract §11. `ErrorCode` also lacks
   `PERMISSION_DENIED`, `CROSS_CASE_RETRIEVAL_BLOCKED` and
   `UNSUPPORTED_CONTRACT_VERSION` listed there.
4. **Audit** exists (table `audit_events`, append-only trigger) but is partial, see below.
5. `min_relevance_score` from the request is ignored: bge-m3 cosine values are
   not comparable with the contract default 0.7. An internal gate of 0.50 is
   used, plus the router's unsupported-law refusal.
6. The legal lexical index is rebuilt on each retrieval request (about 1.4k
   rows). Cache it before serving real traffic.
7. No rate limiting or request-size limits.

## Running in Docker (Phase 8)

```powershell
.\scripts\run_dev.ps1 -AllowPending      # db + api on http://localhost:8000
```

* The API container reads PostgreSQL at `db:5432` and Ollama at
  `host.docker.internal:11434` (Ollama stays on the host for GPU/CPU access).
* The image contains only `app/` and the three `*_manifest.json` files (law
  number/year for citations); corpus text and embeddings live in PostgreSQL, so
  index them first (README: "Reproduce from scratch").
* `.env` is never copied into the image; configuration comes from compose
  environment variables (`.env.example` lists them).
* The container runs as a non-root user and has a health check on `/v1/health`.
* With every source still `PENDING_REVIEW` and `ALLOW_PENDING_SOURCES=0` (the
  default) the legal track refuses every question. This was checked in the
  container: dev mode answers, production mode returns `NO_LEGAL_SOURCE`.
* Image size is about 700 MB because the runtime installs the full
  `requirements.txt` (PyMuPDF and pytest are not needed to serve); split the
  requirements when size matters.

## Case ingestion (`POST /v1/ingest/case`)

Takes `CaseRAGIngestInput`, returns `CaseRAGIngestOutput` (contract ADR-05: Member 1
chunks, this service indexes them as given).

* Contract validators reject unauthorized versions, pending entities, stale findings.
  The service also rejects chunk offsets past the page text (422 `VALIDATION_ERROR`)
  and chunk ids already owned by another org/case (403 `CROSS_TENANT_ACCESS_DENIED`).
* Atomic: any failure rolls the whole payload back.
* A document's new version replaces only that document's old chunks.
* Same `job_id` returns the stored result (table `ingest_jobs`), no double indexing.
* Citations use page + character offsets. `bbox` is stored only if the chunk has a
  valid `metadata["bbox"]`; `metadata` keys read: `document_name`, `document_type`,
  `chunk_type`, `clause_label`, `section_title`, `bbox`.
* Approved entities are indexed as `ENTITY` chunks (`field_key: value`) and
  non-dismissed verified findings as `FINDING` chunks (`title: description`), cited at
  their source page/bbox; findings citing an unauthorized version reject the payload.
  `entity_count` counts entities; `chunk_count` counts document chunks only.
* `approved_evidence` is validated but not indexed separately (entities and findings
  already carry their evidence references). Entity/finding text is a structured
  restatement, not verbatim source text.
* **Delete:** `POST /v1/ingest/case/delete-document` (`organization_id`, `case_id`,
  `document_id`, `auth_context`) removes every chunk of that document (all versions,
  entities, findings). Scoped by organization and case in SQL; a document id from
  another case deletes 0; repeating it returns 0. The request model is service-local
  (the shared contract has no delete payload), so the backend must agree on it.
  Deleting is permanent and unaudited (no audit sink yet).
* **Not done:** audit events.

## Legal ingestion (`POST /v1/ingest/legal`)

Takes `LegalRAGIngestInput`, returns `LegalRAGIngestOutput`.

* Only statutes with a tested parser are accepted, identified by
  (`law_number`, `law_year`): Civil Code 131/1948, Constitution 2019/2019,
  Arbitration Law 27/1994. Anything else returns 422 `UNSUPPORTED_FORMAT`.
* `source_file_path` is resolved inside `LEGAL_SOURCE_DIR` only (traversal, non-PDF
  and missing files are refused: 422/404). In compose the folder is mounted
  read-only at `/legal_sources` (`LEGAL_SOURCE_HOST_DIR`).
* The same parser output as the build scripts is indexed (test: ingested arbitration
  articles equal the built corpus). `legal_source_id` comes from the parser registry,
  not the caller; `corpus_version` and `approval_status` come from the caller.
* **Caller can set `APPROVED`.** Only the service token protects that; there is no
  review workflow yet. Treat the endpoint as internal.
* Synchronous: a civil-code ingest embeds ~1,100 articles and can take minutes; a job
  queue is needed before exposing it to a user-facing request.
* Same `job_id` returns the stored result.

**Answer side:** ENTITY/FINDING hits are cited (the citation's `quoted_text` is the
restatement) but never emitted as `QUOTED` segments, and the model sees them labelled
«حقيقة معتمدة» / «ملاحظة من تحليل القضية (ليست نصاً من المستند)». Backend/UI should
not present a citation to such a chunk as a verbatim excerpt (no field marks it yet:
the contract has no chunk-type on `CaseCitation`).

## Signature verification
See `docs/auth_signature.md` (Ed25519, canonical payload proposed by this service, not yet agreed with the backend).

## Machine-readable API and Node client
* `contracts/openapi.json`: OpenAPI 3 for every endpoint, with the real error envelope
  (`{"error": ErrorDetail}`) on 401/403/404/422/500/503. Regenerate with
  `python scripts/export_contracts.py` (`--check` fails when stale; a test runs it).
* `contracts/examples/*.json`: valid request bodies (validated by tests).
* `contracts/auth_signature_vector.json`: signed AuthContext test vector (TEST key).
* `clients/node/`: signer + client (`RagClient`), no dependencies. Try it:
  `node clients/node/e2e.mjs <baseUrl> <serviceToken> <seedBase64>`.

## Audit trail (`audit_events`)
Append-only (update/delete are refused by a trigger; truncate is not blocked). Metadata is
short scalars only: question, answer, text, tokens and signatures are stripped.

Written: `ACCESS_DENIED/DENIED` for invalid signature (`AUTH_SIGNATURE_INVALID`), cross-case
question (`CROSS_CASE_REQUEST`), cross-tenant ingest (`CROSS_TENANT_ACCESS_DENIED`) and
expired / unverified-membership contexts rejected while parsing the body;
`CHAT_QUERY` (mode, status, route only); `RETENTION_DELETE` on document deletion.

**Not covered:**
* Service-token failures and `/v1/retrieval/*` rejections have no user id, and
  `AuditEvent` requires an actor, so they are logged, not audited.
* On a signature failure the actor is read from the unverified context
  (`actor_verified: false` in metadata).
* Writing is best effort: if the audit insert fails the request still succeeds or is
  still denied, and the failure goes to the `sanad.audit` logger.
* Successful ingests are not audited (no matching `AuditAction`).
* No retention policy, export or reader endpoint for the log yet.
* Test runs leave a few rows in the development database; nothing deletes them.
