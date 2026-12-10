"""Write the files the backend (Node) team consumes into ``contracts/``.

    python scripts/export_contracts.py          # regenerate
    python scripts/export_contracts.py --check  # fail if the files are out of date

* ``openapi.json``                 the HTTP API (generate a typed client from it)
* ``auth_signature_vector.json``   a signed AuthContext with the exact canonical bytes
* ``examples/*.json``              valid request bodies (validated against the models)

Everything is deterministic (fixed ids, fixed 2099 expiry, fixed TEST key) so
``--check`` can run in tests and CI.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.api.main import app  # noqa: E402
from app.ingest.case_rag import CaseDocumentDeleteRequest  # noqa: E402
from app.security.auth_signature import canonical_payload, sign_auth_context  # noqa: E402
from app.shared.enums.statuses import AssistantMode, RetrievalPolicy  # noqa: E402
from app.shared.schemas.assistant import AssistantRequest  # noqa: E402
from app.shared.schemas.auth import AuthContext, AuthorizedDocumentVersion  # noqa: E402
from app.shared.schemas.documents import DocumentChunk  # noqa: E402
from app.shared.schemas.member4 import CaseRAGIngestInput, LegalRAGIngestInput, PageText  # noqa: E402

OUT = ROOT / "contracts"
# TEST ONLY. Never use this key anywhere real.
TEST_SEED = bytes(range(1, 33))
ORG = UUID("11111111-1111-4111-8111-111111111111")
CASE = UUID("22222222-2222-4222-8222-222222222222")
USER = UUID("33333333-3333-4333-8333-333333333333")
DOC1 = UUID("aaaaaaaa-0000-4000-8000-000000000001")
VER1 = UUID("bbbbbbbb-0000-4000-8000-000000000001")
DOC2 = UUID("aaaaaaaa-0000-4000-8000-000000000002")
VER2 = UUID("bbbbbbbb-0000-4000-8000-000000000002")
ISSUED = datetime(2026, 1, 1, 12, 0, 0, 123000, tzinfo=timezone.utc)
EXPIRES = datetime(2099, 1, 1, 12, 0, 0, 0, tzinfo=timezone.utc)


def cid(n: int) -> UUID:
    return UUID(f"eeeeeeee-0000-4000-8000-{n:012d}")


def private_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(TEST_SEED)


def signed_context(case: bool = True, unsorted: bool = False) -> AuthContext:
    versions = [AuthorizedDocumentVersion(document_id=DOC1, document_version_id=VER1)]
    if unsorted:  # deliberately in descending order: the signer must sort
        versions = [AuthorizedDocumentVersion(document_id=DOC2, document_version_id=VER2), *versions]
    ctx = AuthContext(
        organization_id=ORG, case_id=CASE if case else None, user_id=USER,
        authorized_document_versions=versions if case else [],
        authorized_document_ids=[DOC2, DOC1] if unsorted else [],
        permissions=["CASE_READ", "ASSISTANT_QUERY"] if unsorted else [],
        issued_at=ISSUED, expires_at=EXPIRES, signature="x", case_membership_verified=case,
    )
    return ctx.model_copy(update={"signature": sign_auth_context(ctx, private_key())})


def build() -> dict:
    files: dict = {}
    files["openapi.json"] = app.openapi()

    pub = private_key().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    vec = signed_context(unsorted=True)
    files["auth_signature_vector.json"] = {
        "WARNING": "TEST KEY ONLY. Use it to check your signer, never in production.",
        "private_key_seed_base64": base64.b64encode(TEST_SEED).decode(),
        "public_key_base64": base64.b64encode(pub).decode(),
        "auth_context": vec.model_dump(mode="json"),
        "canonical_payload": canonical_payload(vec).decode("utf-8"),
        "signature_base64": vec.signature,
    }

    ctx = signed_context(case=True)
    legal_ctx = signed_context(case=False)
    files["examples/assistant_request_legal.json"] = AssistantRequest(
        organization_id=ORG, user_id=USER, question="ما تعريف عقد البيع في القانون المدني؟",
        mode=AssistantMode.AUTO, auth_context=legal_ctx,
        correlation_id=UUID("eeeeeeee-0000-4000-8000-000000000001"),
        retrieval_policy=RetrievalPolicy.APPROVED_SOURCES_ONLY,
    ).model_dump(mode="json")
    files["examples/assistant_request_case.json"] = AssistantRequest(
        organization_id=ORG, user_id=USER, case_id=CASE, question="ما تاريخ استحقاق المبلغ المتبقي؟",
        mode=AssistantMode.AUTO, auth_context=ctx, retrieval_policy=RetrievalPolicy.AUTHORIZED_ONLY,
        correlation_id=UUID("eeeeeeee-0000-4000-8000-000000000002"),
    ).model_dump(mode="json")

    text = "البند الأول: الثمن مليون جنيه."
    chunk = DocumentChunk(
        id=UUID("cccccccc-0000-4000-8000-000000000001"), created_at=ISSUED, updated_at=ISSUED,
        version_id=VER1, document_id=DOC1, chunk_index=0, content=text, token_count=6,
        page_start=1, page_end=1, start_char_offset=0, end_char_offset=len(text),
        metadata={"document_name": "عقد بيع.pdf", "document_type": "CONTRACT"},
    )
    page = PageText(document_id=DOC1, version_id=VER1, page_number=1, text=text, raw_text=text,
                    correlation_id=cid(10))
    files["examples/case_ingest_input.json"] = CaseRAGIngestInput(
        job_id=UUID("dddddddd-0000-4000-8000-000000000001"), organization_id=ORG, case_id=CASE,
        correlation_id=cid(11),
        chunks=[chunk], page_texts=[page],
        authorized_document_versions=[AuthorizedDocumentVersion(document_id=DOC1, document_version_id=VER1)],
        auth_context=ctx,
    ).model_dump(mode="json")
    files["examples/case_delete_request.json"] = CaseDocumentDeleteRequest(
        organization_id=ORG, case_id=CASE, document_id=DOC1, auth_context=ctx, correlation_id=cid(12),
    ).model_dump(mode="json")
    files["examples/legal_ingest_input.json"] = LegalRAGIngestInput(
        job_id=UUID("dddddddd-0000-4000-8000-000000000002"), source_file_path="قانون التحكيم ف المواد المدنية والتجارية.pdf",
        law_name="قانون التحكيم في المواد المدنية والتجارية", law_number="27", law_year=1994,
        corpus_version="1.0.0", source_reference="official-gazette", approval_status="PENDING_REVIEW",
        correlation_id=cid(13),
    ).model_dump(mode="json")
    return files


def render(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    stale = []
    for name, obj in build().items():
        path = OUT / name
        text = render(obj)
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
                stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            print("wrote", path.relative_to(ROOT))
    if stale:
        print("out of date (run scripts/export_contracts.py):", ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
