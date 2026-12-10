import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createPublicKey, verify } from "node:crypto";
import { loadPrivateKey, canonicalPayload, signAuthContext } from "./sanad-rag-client.mjs";

const vec = JSON.parse(readFileSync(new URL("../../contracts/auth_signature_vector.json", import.meta.url), "utf8"));
const { signature, ...ctxWithoutSig } = vec.auth_context;

test("canonical payload is byte-identical to the Python reference", () => {
  assert.equal(canonicalPayload(ctxWithoutSig).toString("utf8"), vec.canonical_payload);
});

test("Ed25519 signature is byte-identical to the Python reference (deterministic)", () => {
  const key = loadPrivateKey(vec.private_key_seed_base64);
  assert.equal(signAuthContext(ctxWithoutSig, key).signature, vec.signature_base64);
});

test("signature verifies with the published public key", () => {
  const raw = Buffer.from(vec.public_key_base64, "base64");
  const spki = Buffer.concat([Buffer.from("302a300506032b6570032100", "hex"), raw]);
  const pub = createPublicKey({ key: spki, format: "der", type: "spki" });
  assert.ok(verify(null, canonicalPayload(ctxWithoutSig), pub, Buffer.from(vec.signature_base64, "base64")));
});

test("list order and id case do not change the signature", () => {
  const key = loadPrivateKey(vec.private_key_seed_base64);
  const shuffled = {
    ...ctxWithoutSig,
    authorized_document_versions: [...ctxWithoutSig.authorized_document_versions].reverse(),
    authorized_document_ids: [...ctxWithoutSig.authorized_document_ids].reverse().map((s) => s.toUpperCase()),
  };
  assert.equal(signAuthContext(shuffled, key).signature, vec.signature_base64);
});

test("any signed field change changes the payload", () => {
  const base = canonicalPayload(ctxWithoutSig).toString();
  for (const patch of [{ case_membership_verified: false }, { issuer: "x" }, { user_id: "00000000-0000-4000-8000-000000000000" }]) {
    assert.notEqual(canonicalPayload({ ...ctxWithoutSig, ...patch }).toString(), base);
  }
});
