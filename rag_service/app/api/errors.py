"""One error envelope for every failure: ``{"error": ErrorDetail}``."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx
import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.ingest.case_rag import IngestError
from app.llm.chat import LLMError
from app.shared.enums.statuses import ErrorCode
from app.shared.schemas.common import ErrorDetail

INTERNAL_ERROR = "INTERNAL_ERROR"  # not in contract §11 yet; see docs/phase6_api.md


class ApiError(Exception):
    def __init__(self, code: str, message: str, status: int, *, retryable: bool = False,
                 details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
        self.retryable, self.details = retryable, details or {}


def envelope(err: ApiError) -> JSONResponse:
    body = ErrorDetail(code=err.code, message=err.message, details=err.details, retryable=err.retryable)
    return JSONResponse(status_code=err.status, content={"error": body.model_dump(mode="json")})


def _clean(errors: List[dict]) -> List[Dict[str, str]]:
    # Never echo the submitted input back: it may hold a question or case text.
    return [{"field": ".".join(str(p) for p in e.get("loc", ()) if p != "body"),
             "message": str(e.get("msg", ""))} for e in errors]


def from_validation(errors: List[dict]) -> ApiError:
    text = " ".join(str(e.get("msg", "")) for e in errors).lower()
    if "expired" in text:
        return ApiError(ErrorCode.AUTH_CONTEXT_EXPIRED.value, "Authorization context has expired.", 401)
    if "case_membership_verified" in text:
        return ApiError(ErrorCode.CASE_ACCESS_DENIED.value, "Case membership was not verified.", 403)
    if "authorization filter is empty" in text:
        return ApiError(ErrorCode.RETRIEVAL_FILTER_EMPTY.value, "Authorization filter is empty.", 403)
    return ApiError(ErrorCode.VALIDATION_ERROR.value, "The request is not valid.", 422,
                    details={"errors": _clean(errors)})


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, exc: ApiError):
        return envelope(exc)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        return envelope(from_validation(exc.errors()))

    @app.exception_handler(IngestError)
    async def _ingest(_: Request, exc: IngestError):
        status = {ErrorCode.CROSS_TENANT_ACCESS_DENIED: 403, ErrorCode.FILE_NOT_FOUND: 404}.get(exc.code, 422)
        return envelope(ApiError(exc.code.value, exc.message, status))

    @app.exception_handler(psycopg.Error)
    async def _db(_: Request, exc: psycopg.Error):
        return envelope(ApiError(ErrorCode.DATABASE_ERROR.value, "Database is unavailable.", 503, retryable=True))

    @app.exception_handler(LLMError)
    @app.exception_handler(httpx.HTTPError)
    async def _model(_: Request, exc: Exception):
        return envelope(ApiError(ErrorCode.MODEL_UNAVAILABLE.value, "The model service is unavailable.", 503,
                                 retryable=True))

    @app.exception_handler(Exception)
    async def _unknown(_: Request, exc: Exception):
        return envelope(ApiError(INTERNAL_ERROR, "Unexpected server error.", 500))
