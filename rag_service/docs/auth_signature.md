# AuthContext signature (Ed25519)

The contract (section 8.2, decision #7) says the backend signs `AuthContext` with Ed25519
and AI services verify it, but does not define the signed bytes. This is the definition the
Dual RAG service implements (`app/security/auth_signature.py`). **The backend must match it
exactly; it has not been agreed with them yet.**

## Signed bytes
JSON of the context **without `signature`**, with exactly these keys:
`organization_id, case_id (null if none), user_id, authorized_document_versions
[{document_id, document_version_id}], authorized_document_ids, permissions, issued_at,
expires_at, issuer, signature_algorithm, case_membership_verified`.

* keys sorted, separators `,` `:` (no spaces), UTF-8, no `\uXXXX` escaping of Arabic;
* UUIDs lowercase with hyphens;
* `issued_at` / `expires_at`: UTC, millisecond precision, `Z` suffix
  (`2026-12-10T09:30:00.000Z`, i.e. JavaScript `toISOString()`);
* lists are sorted: versions by (`document_id`, `document_version_id`), ids and
  permissions as strings.

The signature is base64 or base64url of the 64 raw bytes. Algorithm field must be `Ed25519`;
`issuer` must equal `SANAD_AUTH_ISSUER` (default `node-backend`).

## Configuration
`SANAD_AUTH_PUBLIC_KEY` = PEM public key, or base64/base64url of the 32 raw key bytes.
Unset = unverified development mode (`/v1/health` shows `auth_signature: UNVERIFIED_DEV_ONLY`).
Set = `/v1/assistant/query`, `/v1/ingest/case` and `/v1/ingest/case/delete-document` return
401 `AUTH_SIGNATURE_INVALID` for a bad or missing signature, before any work or write.

## Reference signer and Node client
`sign_auth_context(ctx, private_key)` in the same module is the executable spec.
`clients/node/sanad-rag-client.mjs` is a dependency-free Node (>= 18) signer and client.
Checked (Node 26): its canonical bytes and Ed25519 signature are byte-identical to the
Python reference on `contracts/auth_signature_vector.json` (a TEST key; never reuse it), and
against a running service with `SANAD_AUTH_PUBLIC_KEY` set a signed request is accepted
while a tampered one is rejected with 401 `AUTH_SIGNATURE_INVALID` (`clients/node/e2e.mjs`,
run by `tests/test_node_client.py`). Still to do with the real backend: confirm it uses
this exact form and your real key pair.

## Limits
* Replay: a valid context works until `expires_at`; there is no nonce or revocation list.
* `/v1/retrieval/*` take a `RetrievalAuthFilter`, not an `AuthContext`, so they cannot be
  verified here; they rely on the service token.
* The legal ingest endpoint has no `AuthContext`; it relies on the service token.
* Key rotation: one key at a time.
