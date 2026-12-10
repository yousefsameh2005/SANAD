"""Ed25519 verification of ``AuthContext`` (contract section 8.2, decision #7).

The contract fixes the algorithm but not the signed bytes, so this module
defines them. **The backend must produce exactly this form** (see
docs/auth_signature.md):

* the payload is the context without ``signature``, as JSON with sorted keys,
  separators ``(",", ":")``, UTF-8, no ASCII escaping;
* UUIDs lowercase hyphenated; timestamps UTC with millisecond precision and a
  ``Z`` suffix (what JavaScript's ``toISOString()`` prints);
* ``authorized_document_versions`` sorted by (document_id, document_version_id),
  ``authorized_document_ids`` and ``permissions`` sorted;
* the signature is base64 or base64url of the 64 raw Ed25519 bytes.

With ``SANAD_AUTH_PUBLIC_KEY`` unset the service runs unverified (development
only; /v1/health says so). With it set, every endpoint that receives an
``AuthContext`` rejects an invalid or missing signature.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from datetime import datetime, timezone
from typing import Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from app.shared.schemas.auth import AuthContext

ALGORITHM = "Ed25519"


class SignatureError(Exception):
    pass


def _ts(value: datetime) -> str:
    utc = value.astimezone(timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def canonical_payload(ctx: AuthContext) -> bytes:
    data = {
        "organization_id": str(ctx.organization_id),
        "case_id": str(ctx.case_id) if ctx.case_id else None,
        "user_id": str(ctx.user_id),
        "authorized_document_versions": sorted(
            (
                {"document_id": str(v.document_id), "document_version_id": str(v.document_version_id)}
                for v in ctx.authorized_document_versions
            ),
            key=lambda v: (v["document_id"], v["document_version_id"]),
        ),
        "authorized_document_ids": sorted(str(i) for i in ctx.authorized_document_ids),
        "permissions": sorted(str(getattr(p, "value", p)) for p in ctx.permissions),
        "issued_at": _ts(ctx.issued_at),
        "expires_at": _ts(ctx.expires_at),
        "issuer": ctx.issuer,
        "signature_algorithm": ctx.signature_algorithm,
        "case_membership_verified": ctx.case_membership_verified,
    }
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _b64decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    try:
        return base64.urlsafe_b64decode((text + pad).replace("+", "-").replace("/", "_"))
    except (binascii.Error, ValueError) as exc:
        raise SignatureError("signature is not valid base64") from exc


def load_public_key(text: str) -> Ed25519PublicKey:
    """PEM (SubjectPublicKeyInfo) or base64/base64url of the 32 raw key bytes."""
    text = text.strip()
    try:
        if text.startswith("-----BEGIN"):
            key = serialization.load_pem_public_key(text.encode())
        else:
            key = Ed25519PublicKey.from_public_bytes(_b64decode(text))
    except (ValueError, SignatureError) as exc:
        raise SignatureError("SANAD_AUTH_PUBLIC_KEY is not a valid Ed25519 public key") from exc
    if not isinstance(key, Ed25519PublicKey):
        raise SignatureError("SANAD_AUTH_PUBLIC_KEY is not an Ed25519 key")
    return key


def configured_key() -> Optional[Ed25519PublicKey]:
    raw = os.getenv("SANAD_AUTH_PUBLIC_KEY", "").strip()
    return load_public_key(raw) if raw else None


def verify_auth_context(ctx: AuthContext, key: Optional[Ed25519PublicKey] = None) -> None:
    """Raise SignatureError unless the context is signed by the backend's key."""
    key = key if key is not None else configured_key()
    if key is None:
        return  # unverified development mode
    if ctx.signature_algorithm != ALGORITHM:
        raise SignatureError(f"unsupported signature algorithm {ctx.signature_algorithm!r}")
    if ctx.issuer != os.getenv("SANAD_AUTH_ISSUER", "node-backend"):
        raise SignatureError("unexpected issuer")
    try:
        key.verify(_b64decode(ctx.signature), canonical_payload(ctx))
    except InvalidSignature as exc:
        raise SignatureError("signature does not match the authorization context") from exc


def sign_auth_context(ctx: AuthContext, private_key: Ed25519PrivateKey) -> str:
    """Reference signer (tests, and an executable spec for the backend)."""
    return base64.b64encode(private_key.sign(canonical_payload(ctx))).decode()
