// SANAD Dual RAG client for Node >= 18. No dependencies.
// Signs AuthContext exactly as the service verifies it (docs/auth_signature.md).
import { createPrivateKey, sign, randomUUID } from "node:crypto";

const PKCS8_ED25519_PREFIX = Buffer.from("302e020100300506032b657004220420", "hex");

/** Private key from a PEM string, or from a base64 32-byte Ed25519 seed. */
export function loadPrivateKey(pemOrSeedBase64) {
  if (pemOrSeedBase64.includes("BEGIN")) return createPrivateKey(pemOrSeedBase64);
  const seed = Buffer.from(pemOrSeedBase64, "base64");
  if (seed.length !== 32) throw new Error("Ed25519 seed must be 32 bytes");
  return createPrivateKey({ key: Buffer.concat([PKCS8_ED25519_PREFIX, seed]), format: "der", type: "pkcs8" });
}

const iso = (value) => new Date(value).toISOString(); // UTC, milliseconds, "Z"
const lower = (u) => String(u).toLowerCase();

function stableStringify(value) {
  if (Array.isArray(value)) return "[" + value.map(stableStringify).join(",") + "]";
  if (value !== null && typeof value === "object") {
    return "{" + Object.keys(value).sort().map((k) => JSON.stringify(k) + ":" + stableStringify(value[k])).join(",") + "}";
  }
  return JSON.stringify(value);
}

/** The exact bytes that are signed. `ctx` is the AuthContext without `signature`. */
export function canonicalPayload(ctx) {
  const versions = (ctx.authorized_document_versions ?? [])
    .map((v) => ({ document_id: lower(v.document_id), document_version_id: lower(v.document_version_id) }))
    .sort((a, b) => (a.document_id + a.document_version_id < b.document_id + b.document_version_id ? -1 : 1));
  const asc = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  const body = {
    organization_id: lower(ctx.organization_id),
    case_id: ctx.case_id ? lower(ctx.case_id) : null,
    user_id: lower(ctx.user_id),
    authorized_document_versions: versions,
    authorized_document_ids: (ctx.authorized_document_ids ?? []).map(lower).sort(asc),
    permissions: [...(ctx.permissions ?? [])].map(String).sort(asc),
    issued_at: iso(ctx.issued_at),
    expires_at: iso(ctx.expires_at),
    issuer: ctx.issuer ?? "node-backend",
    signature_algorithm: ctx.signature_algorithm ?? "Ed25519",
    case_membership_verified: Boolean(ctx.case_membership_verified),
  };
  return Buffer.from(stableStringify(body), "utf8");
}

/** Returns a complete, signed AuthContext. */
export function signAuthContext(ctx, privateKey) {
  const full = {
    authorized_document_versions: [],
    authorized_document_ids: [],
    permissions: [],
    issuer: "node-backend",
    signature_algorithm: "Ed25519",
    case_membership_verified: false,
    case_id: null,
    ...ctx,
    issued_at: iso(ctx.issued_at),
    expires_at: iso(ctx.expires_at),
  };
  const signature = sign(null, canonicalPayload(full), privateKey).toString("base64");
  return { ...full, signature };
}

export class RagError extends Error {
  constructor(status, error, correlationId) {
    super(error?.message ?? `HTTP ${status}`);
    this.status = status;
    this.code = error?.code;
    this.retryable = Boolean(error?.retryable);
    this.details = error?.details ?? {};
    this.correlationId = correlationId;
  }
}

export class RagClient {
  constructor({ baseUrl, serviceToken, privateKey, timeoutMs = 120_000 }) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.serviceToken = serviceToken;
    this.privateKey = privateKey;
    this.timeoutMs = timeoutMs;
  }

  /** Build a signed AuthContext. The backend resolves roles/permissions server-side. */
  authContext({ organizationId, userId, caseId = null, documentVersions = [], permissions = [], ttlSeconds = 3600 }) {
    const now = Date.now();
    return signAuthContext(
      {
        organization_id: organizationId, user_id: userId, case_id: caseId,
        authorized_document_versions: documentVersions, permissions,
        case_membership_verified: caseId !== null,
        issued_at: now, expires_at: now + ttlSeconds * 1000,
      },
      this.privateKey,
    );
  }

  async #call(method, path, body, correlationId = randomUUID()) {
    const res = await fetch(this.baseUrl + path, {
      method,
      headers: {
        "content-type": "application/json",
        "x-correlation-id": correlationId,
        ...(this.serviceToken ? { "x-service-token": this.serviceToken } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(this.timeoutMs),
    });
    const json = await res.json().catch(() => ({}));
    if (!res.ok && !(path === "/v1/health" && json.status)) throw new RagError(res.status, json.error, correlationId);
    return json;
  }

  health() { return this.#call("GET", "/v1/health"); }
  query(request) { return this.#call("POST", "/v1/assistant/query", request); }
  ingestCase(input) { return this.#call("POST", "/v1/ingest/case", input); }
  deleteCaseDocument(request) { return this.#call("POST", "/v1/ingest/case/delete-document", request); }
  ingestLegal(input) { return this.#call("POST", "/v1/ingest/legal", input); }
}
