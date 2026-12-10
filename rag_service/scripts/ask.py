"""Ask the Dual RAG pipeline a question from the terminal (no API, no auth needed).

    python scripts/ask.py "ما تعريف عقد البيع؟"
    python scripts/ask.py "ما تاريخ استحقاق المبلغ المتبقي؟" --case case_001
    python scripts/ask.py "..." --case case_001 --mode HYBRID
    python scripts/ask.py "..." --case case_002 --other-case-docs   # isolation check

Uses PENDING_REVIEW legal sources (development). Prints the answer, status,
citations and the quoted evidence so you can judge it yourself.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.answer.citations import load_source_infos  # noqa: E402
from app.answer.pipeline import Services, answer_request  # noqa: E402
from app.embed.ollama import from_env as embedder_from_env  # noqa: E402
from app.llm.chat import OllamaChat  # noqa: E402
from app.shared.enums.statuses import AssistantMode, RetrievalPolicy  # noqa: E402
from app.shared.schemas.assistant import AssistantRequest  # noqa: E402
from app.shared.schemas.auth import AuthContext, AuthorizedDocumentVersion  # noqa: E402
from app.store.db import connect  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question")
    ap.add_argument("--case", help="fixture case key, e.g. case_001 or case_002")
    ap.add_argument("--mode", default="AUTO", choices=[m.value for m in AssistantMode])
    ap.add_argument("--model", default="qwen2.5:3b")
    ap.add_argument("--other-case-docs", action="store_true",
                    help="send an empty authorization list (must be refused, never leak)")
    args = ap.parse_args()

    manifest = None
    if args.case:
        manifest = json.loads((ROOT / "fixtures" / args.case / "case.json").read_text(encoding="utf-8"))
    org = UUID(manifest["organization_id"]) if manifest else uuid4()
    user = uuid4()
    versions = [] if (args.other_case_docs or not manifest) else [
        AuthorizedDocumentVersion(document_id=UUID(d["document_id"]), document_version_id=UUID(d["version_id"]))
        for d in manifest["documents"]
    ]
    ctx = AuthContext(
        organization_id=org, user_id=user, case_id=UUID(manifest["case_id"]) if manifest else None,
        authorized_document_versions=versions, case_membership_verified=bool(manifest),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1), signature="dev",
    )
    request = AssistantRequest(
        organization_id=org, user_id=user, case_id=ctx.case_id, question=args.question,
        mode=AssistantMode(args.mode), auth_context=ctx,
        retrieval_policy=RetrievalPolicy.AUTHORIZED_ONLY if manifest else RetrievalPolicy.APPROVED_SOURCES_ONLY,
    )
    names = {UUID(d["document_id"]): d["filename"] for d in manifest["documents"]} if manifest else {}
    conn = connect()
    svc = Services(conn, embedder_from_env(), OllamaChat(model=args.model),
                   load_source_infos(ROOT / "data" / "processed"), names, legal_approved_only=False)
    response = answer_request(request, svc)

    print(f"\nstatus : {response.status.value}"
          + (f"   abstention: {response.abstention_code.value}" if response.abstention_code else ""))
    rm = response.routing_metadata
    print(f"route  : {rm.outcome.value} -> {[r.value for r in rm.selected_rags]}")
    for part in response.answer_parts:
        print(f"\n--- {part.source_scope.value}: {part.status.value}"
              + (f" ({part.abstention_code.value})" if part.abstention_code else ""))
        for seg in part.segments:
            tag = "اقتباس" if seg.kind.value == "QUOTED" else "إجابة"
            print(f"  [{tag}] {seg.text}")
        for c in part.citations.legal_citations:
            print(f"  ↳ {c.law_name} - المادة {c.article_number}")
        for c in part.citations.case_citations:
            print(f"  ↳ {c.document_name} - صفحة {c.page_number}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
