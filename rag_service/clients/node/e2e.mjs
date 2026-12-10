// End-to-end check against a running service: node e2e.mjs <baseUrl> <serviceToken> <seedBase64>
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { RagClient, RagError, loadPrivateKey } from "./sanad-rag-client.mjs";

const [baseUrl, token, seed] = process.argv.slice(2);
const client = new RagClient({ baseUrl, serviceToken: token, privateKey: loadPrivateKey(seed) });
const org = randomUUID(), user = randomUUID(), kase = randomUUID(), doc = randomUUID(), ver = randomUUID();

const health = await client.health();
assert.equal(health.auth_signature, "VERIFIED");

const ctx = client.authContext({ organizationId: org, userId: user, caseId: kase,
  documentVersions: [{ document_id: doc, document_version_id: ver }] });
const req = { organization_id: org, case_id: kase, document_id: doc, auth_context: ctx };

const ok = await client.deleteCaseDocument(req);                       // signed -> accepted
assert.equal(ok.deleted_chunks, 0);

const tampered = { ...req, auth_context: { ...ctx, case_membership_verified: true, permissions: ["EXPORT"] } };
await assert.rejects(client.deleteCaseDocument(tampered),              // payload changed -> rejected
  (e) => e instanceof RagError && e.status === 401 && e.code === "AUTH_SIGNATURE_INVALID");

const wrongToken = new RagClient({ baseUrl, serviceToken: "nope", privateKey: loadPrivateKey(seed) });
await assert.rejects(wrongToken.deleteCaseDocument(req),
  (e) => e instanceof RagError && e.status === 401 && e.code === "UNAUTHORIZED_ACCESS");

const bad = { ...req, case_id: randomUUID() };                          // scope mismatch -> validation error
await assert.rejects(client.deleteCaseDocument(bad), (e) => e.status === 422 && e.code === "VALIDATION_ERROR");
console.log("node e2e ok");
