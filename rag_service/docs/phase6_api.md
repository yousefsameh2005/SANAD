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

1. **`AuthContext.signature` is not verified.** The signed payload and
   algorithm are open decision #7 (contract §17); the API only checks expiry,
   case membership and the explicit authorized-version list. A shared
   `SANAD_SERVICE_TOKEN` header protects the service itself; unset means open
   (shown as `OPEN_DEV_ONLY` in `/v1/health`).
2. **Document names.** The index stores no filename, so case citations fall
   back to the document type unless the caller supplies names. The backend
   should pass them, or ingestion should store them.
3. `INTERNAL_ERROR` is not in contract §11. `ErrorCode` also lacks
   `PERMISSION_DENIED`, `CROSS_CASE_RETRIEVAL_BLOCKED` and
   `UNSUPPORTED_CONTRACT_VERSION` listed there.
4. Security rejections should write `AuditEvent(ACCESS_DENIED)` (§11 rule);
   no audit sink exists in this service yet.
5. `min_relevance_score` from the request is ignored: bge-m3 cosine values are
   not comparable with the contract default 0.7. An internal gate of 0.50 is
   used, plus the router's unsupported-law refusal.
6. The legal lexical index is rebuilt on each retrieval request (about 1.4k
   rows). Cache it before serving real traffic.
7. No rate limiting or request-size limits.
