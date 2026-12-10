"""FastAPI service for Member 4 (Dual RAG).

Endpoints
  GET  /v1/health            liveness + dependencies (no secrets)
  POST /v1/assistant/query   AssistantRequest -> AssistantResponse
  POST /v1/retrieval/legal   RetrievalRequest -> RetrievalResponse (statutes)
  POST /v1/retrieval/case    RetrievalRequest -> RetrievalResponse (case documents)
  POST /v1/ingest/case       CaseRAGIngestInput -> CaseRAGIngestOutput (index a case)
  POST /v1/ingest/case/delete-document  remove one document from a case index
  POST /v1/ingest/legal      LegalRAGIngestInput -> LegalRAGIngestOutput (index a known statute)

Security notes
* Service-to-service token (``X-Service-Token`` vs ``SANAD_SERVICE_TOKEN``).
  Unset = open, for local development only; /v1/health reports it.
* ``AuthContext.signature`` is verified (Ed25519) when ``SANAD_AUTH_PUBLIC_KEY`` is
  set; otherwise the service runs unverified (dev only). The signed bytes are our
  proposal, not yet agreed with the backend: see docs/auth_signature.md.
* Legal answers read APPROVED sources only unless ``ALLOW_PENDING_SOURCES=1``.
"""

from __future__ import annotations

import hmac
import os
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Iterator, Optional

import httpx
from fastapi import Depends, FastAPI, Header, Request
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.answer.citations import (
    case_citation_from_hit,
    legal_citation_from_hit,
    load_source_infos,
)
from app.answer.pipeline import Services, answer_request
from app.api import errors
from app.api.errors import ApiError
from app.embed.ollama import from_env as embedder_from_env
from app.audit import log as audit
from app.shared.enums.statuses import AuditAction, AuditOutcome
from app.security.auth_signature import SignatureError, configured_key, verify_auth_context
from app.ingest.case_rag import IngestError
from app.ingest.case_rag import (
    CaseDocumentDeleteRequest,
    CaseDocumentDeleteResult,
    delete_case_document,
    ingest_case,
)
from app.ingest.legal_rag import ingest_legal
from app.llm.chat import OllamaChat
from app.routing.router import route
from app.retrieval.search import CaseRetriever, LegalRetriever, dense_case, dense_legal
from app.shared.enums.statuses import AssistantMode, ErrorCode, RagType, RouterOutcome
from app.shared.schemas.assistant import AssistantRequest, AssistantResponse
from app.shared.schemas.citations import CitationResolution
from app.shared.schemas.common import ErrorDetail
from app.shared.schemas.member4 import (
    CaseRAGIngestInput,
    CaseRAGIngestOutput,
    LegalRAGIngestInput,
    LegalRAGIngestOutput,
    RetrievalMetadata,
    RetrievalRequest,
    RetrievalResponse,
)
from app.store.db import connect

ROOT = Path(__file__).resolve().parents[2]
RETRIEVAL_GATE = 0.50  # same loose dense gate as the answer layer


def allow_pending() -> bool:
    return os.environ.get("ALLOW_PENDING_SOURCES") == "1"


@lru_cache(maxsize=1)
def _shared():
    return embedder_from_env(), OllamaChat.from_env(), load_source_infos(ROOT / "data" / "processed")


def get_services() -> Iterator[Services]:
    embedder, chat, infos = _shared()
    conn = connect()
    try:
        yield Services(conn, embedder, chat, infos, {}, legal_approved_only=not allow_pending())
    finally:
        conn.close()


def require_token(x_service_token: Optional[str] = Header(default=None)) -> None:
    expected = os.environ.get("SANAD_SERVICE_TOKEN")
    if not expected:
        return  # development: documented, and visible in /v1/health
    if not x_service_token or not hmac.compare_digest(x_service_token, expected):
        raise ApiError(ErrorCode.UNAUTHORIZED_ACCESS.value, "Missing or invalid service token.", 401)


class HealthReport(BaseModel):
    status: str  # ok | degraded | unavailable (HTTP 503 unless ok)
    database: bool
    ollama: bool
    auth_signature: str  # VERIFIED | UNVERIFIED_DEV_ONLY
    auth: str  # token | OPEN_DEV_ONLY
    legal_sources: str
    legal_chunks: Optional[int] = None
    legal_chunks_approved: Optional[int] = None
    case_chunks: Optional[int] = None
    models_present: Optional[bool] = None


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


_ERROR_STATUSES = {
    "401": "UNAUTHORIZED_ACCESS | AUTH_CONTEXT_EXPIRED | AUTH_SIGNATURE_INVALID",
    "403": "CASE_ACCESS_DENIED | CROSS_TENANT_ACCESS_DENIED | RETRIEVAL_FILTER_EMPTY",
    "404": "FILE_NOT_FOUND (legal ingest)",
    "422": "VALIDATION_ERROR | UNSUPPORTED_FORMAT | EXTRACTION_EMPTY",
    "500": "INTERNAL_ERROR",
    "503": "DATABASE_ERROR | MODEL_UNAVAILABLE (retryable)",
}


def _document_errors(app: FastAPI) -> dict:
    """OpenAPI describes the real error envelope, not FastAPI's default 422 body."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes,
                         description="Dual RAG service. Errors are always {\"error\": ErrorDetail}.")
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    components.pop("HTTPValidationError", None)
    components.pop("ValidationError", None)
    envelope_ref = {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}}}
    for path, ops in schema["paths"].items():
        for method, op in ops.items():
            if path == "/v1/health":
                continue
            for status, codes in _ERROR_STATUSES.items():
                if status == "404" and path != "/v1/ingest/legal":
                    continue
                op["responses"][status] = {"description": codes, **envelope_ref}
    health = schema["paths"]["/v1/health"]["get"]["responses"]
    health["503"] = {"description": "A dependency is unavailable or degraded",
                     "content": {"application/json": {"schema": {"$ref": "#/components/schemas/HealthReport"}}}}
    if "ErrorEnvelope" not in components:
        components["ErrorEnvelope"] = ErrorEnvelope.model_json_schema(ref_template="#/components/schemas/{model}")
        for name, sub in components["ErrorEnvelope"].pop("$defs", {}).items():
            components.setdefault(name, sub)
    app.openapi_schema = schema
    return schema


def check_signature(ctx, svc: Services, *, path: str, correlation_id=None) -> None:
    """401 AUTH_SIGNATURE_INVALID unless the context is signed by the backend.

    A rejection is audited. The actor ids come from the *unverified* context, so
    the event says so (``actor_verified: false``).
    """
    try:
        verify_auth_context(ctx)
    except SignatureError as exc:
        audit.denied(svc.conn, actor_id=ctx.user_id, organization_id=ctx.organization_id, case_id=ctx.case_id,
                     reason=ErrorCode.AUTH_SIGNATURE_INVALID.value, path=path, actor_verified=False,
                     correlation_id=correlation_id)
        raise ApiError(ErrorCode.AUTH_SIGNATURE_INVALID.value, str(exc), 401) from exc


def create_app() -> FastAPI:
    app = FastAPI(title="SANAD Dual RAG", version="0.1.0")
    errors.install(app)
    app.openapi = lambda: _document_errors(app)  # type: ignore[method-assign]

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        cid = request.headers.get("x-correlation-id") or str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Correlation-Id"] = cid
        return response

    @app.get("/v1/health", response_model=HealthReport, responses={503: {"model": HealthReport}})
    def health():
        report = {"status": "ok", "database": False, "ollama": False,
                  "auth_signature": "VERIFIED" if os.environ.get("SANAD_AUTH_PUBLIC_KEY") else "UNVERIFIED_DEV_ONLY",
                  "auth": "token" if os.environ.get("SANAD_SERVICE_TOKEN") else "OPEN_DEV_ONLY",
                  "legal_sources": "PENDING_REVIEW allowed" if allow_pending() else "APPROVED only"}
        try:
            conn = connect(timeout=2)
            try:
                legal, approved = conn.execute(
                    "SELECT count(*), count(*) FILTER (WHERE approval_status='APPROVED') FROM legal_chunks"
                ).fetchone()
                (case,) = conn.execute("SELECT count(*) FROM case_chunks").fetchone()
                report.update(database=True, legal_chunks=legal, legal_chunks_approved=approved, case_chunks=case)
            finally:
                conn.close()
        except Exception:  # noqa: BLE001
            report["status"] = "unavailable"
        try:
            base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
            models = {m["name"] for m in httpx.get(f"{base}/api/tags", timeout=2).json().get("models", [])}
            report["ollama"] = True
            report["models_present"] = any(m.startswith("bge-m3") for m in models) and any(
                m.startswith(os.environ.get("LLM_MODEL", "qwen2.5:3b")) for m in models)
            if not report["models_present"]:
                report["status"] = "degraded"
        except Exception:  # noqa: BLE001
            report["status"] = "unavailable"
        if not report["database"] or not report["ollama"]:
            report["status"] = "unavailable"
        return JSONResponse(status_code=200 if report["status"] == "ok" else 503, content=report)

    @app.post("/v1/assistant/query", response_model=AssistantResponse, dependencies=[Depends(require_token)])
    def assistant_query(request: AssistantRequest, svc: Services = Depends(get_services)):
        check_signature(request.auth_context, svc, path="/v1/assistant/query", correlation_id=request.correlation_id)
        response = answer_request(request, svc)
        code = response.abstention_code
        if code is not None and code.value == "CROSS_CASE_REQUEST":
            audit.denied(svc.conn, actor_id=request.user_id, organization_id=request.organization_id,
                         case_id=request.case_id, reason=code.value, path="/v1/assistant/query",
                         correlation_id=request.correlation_id)
        else:  # metadata only: never the question or the answer
            audit.record(svc.conn, actor_id=request.user_id, organization_id=request.organization_id,
                         case_id=request.case_id, action=AuditAction.CHAT_QUERY,
                         outcome=AuditOutcome.FAILURE if response.status.value == "FAILED" else AuditOutcome.SUCCESS,
                         correlation_id=request.correlation_id,
                         metadata={"mode": request.mode.value, "status": response.status.value,
                                   "route": response.routing_metadata.outcome.value})
        return response

    @app.post("/v1/retrieval/legal", response_model=RetrievalResponse, dependencies=[Depends(require_token)])
    def retrieval_legal(request: RetrievalRequest, svc: Services = Depends(get_services)):
        started = time.perf_counter()
        approved_only = not allow_pending()
        # Same guard as the assistant: laws that are not indexed are refused
        # by name, because a similarity gate alone cannot tell them apart.
        decision = route(request.query, AssistantMode.LEGAL)
        refused = decision.metadata.outcome == RouterOutcome.UNSUPPORTED
        sources = decision.source_ids
        top = [] if refused else dense_legal(
            svc.conn, svc.embedder.embed_query(request.query), k=1,
            approved_only=approved_only, source_ids=sources)
        hits = []
        if top and top[0].score >= RETRIEVAL_GATE:
            hits = LegalRetriever(svc.conn, svc.embedder, approved_only=approved_only,
                                  source_ids=sources).search(request.query, k=request.top_k)
        return _retrieval_response(
            request, RagType.LEGAL, started, hits_n=len(hits), total=len(top),
            citations=CitationResolution(legal_citations=[
                legal_citation_from_hit(h, svc.infos, relevance_score=top[0].score) for h in hits]),
            filters={"approved_only": approved_only},
        )

    @app.post("/v1/retrieval/case", response_model=RetrievalResponse, dependencies=[Depends(require_token)])
    def retrieval_case(request: RetrievalRequest, svc: Services = Depends(get_services)):
        started = time.perf_counter()
        auth = request.auth_filter
        auth.validate_not_empty()
        top = dense_case(svc.conn, svc.embedder.embed_query(request.query), auth, k=1)
        hits = []
        if top and top[0].score >= RETRIEVAL_GATE:
            hits = CaseRetriever(svc.conn, svc.embedder).search(request.query, auth, k=request.top_k)
        return _retrieval_response(
            request, RagType.CASE, started, hits_n=len(hits), total=len(top),
            citations=CitationResolution(case_citations=[
                case_citation_from_hit(h, svc.document_names.get(h.document_id) or h.document_name or h.document_type,
                                       relevance_score=top[0].score) for h in hits]),
            filters={"case_scoped": True},
        )

    @app.post("/v1/ingest/case", response_model=CaseRAGIngestOutput, dependencies=[Depends(require_token)])
    def ingest_case_endpoint(request: CaseRAGIngestInput, svc: Services = Depends(get_services)):
        check_signature(request.auth_context, svc, path="/v1/ingest/case", correlation_id=request.correlation_id)
        model = getattr(svc.embedder, "model", "bge-m3")
        try:
            return ingest_case(svc.conn, svc.embedder, request, embedding_model=model)
        except IngestError as exc:
            if exc.code == ErrorCode.CROSS_TENANT_ACCESS_DENIED:
                audit.denied(svc.conn, actor_id=request.auth_context.user_id, organization_id=request.organization_id,
                             case_id=request.case_id, reason=exc.code.value, path="/v1/ingest/case",
                             correlation_id=request.correlation_id)
            raise

    @app.post("/v1/ingest/case/delete-document", response_model=CaseDocumentDeleteResult,
              dependencies=[Depends(require_token)])
    def delete_case_document_endpoint(request: CaseDocumentDeleteRequest, svc: Services = Depends(get_services)):
        check_signature(request.auth_context, svc, path="/v1/ingest/case/delete-document",
                        correlation_id=request.correlation_id)
        result = delete_case_document(svc.conn, request)
        audit.record(svc.conn, actor_id=request.auth_context.user_id, organization_id=request.organization_id,
                     case_id=request.case_id, action=AuditAction.RETENTION_DELETE, outcome=AuditOutcome.SUCCESS,
                     correlation_id=request.correlation_id,
                     metadata={"target": "case_index_document", "document_id": request.document_id,
                               "deleted_chunks": result.deleted_chunks})
        return result

    @app.post("/v1/ingest/legal", response_model=LegalRAGIngestOutput, dependencies=[Depends(require_token)])
    def ingest_legal_endpoint(request: LegalRAGIngestInput, svc: Services = Depends(get_services)):
        model = getattr(svc.embedder, "model", "bge-m3")
        return ingest_legal(svc.conn, svc.embedder, request, embedding_model=model)

    return app


def _retrieval_response(request, rag, started, *, hits_n, total, citations, filters) -> RetrievalResponse:
    ms = int((time.perf_counter() - started) * 1000)
    return RetrievalResponse(
        query=request.query,
        citations=citations,
        retrieval_metadata=RetrievalMetadata(
            rag_type=rag, query=request.query, filters_applied=filters, total_candidates=total,
            retrieved_count=hits_n, retrieval_time_ms=ms, min_relevance_score=RETRIEVAL_GATE),
        abstention=hits_n == 0,
        abstention_reason=None if hits_n else "No source passed the relevance gate.",
        processing_duration_ms=ms,
    )


app = create_app()
