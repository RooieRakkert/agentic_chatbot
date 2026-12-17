"""The HTTP API (blueprint §15). Thin: validation, identity, error mapping; logic is in ChatService.

Every error has the same body, with a stable machine-readable code:
    {"error": {"code": "not_found", "message": "...", "request_id": "..."}}
"""

import logging
import threading
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from knowledge_platform.api.auth import RANK, Authenticator, AuthError, authenticator_from
from knowledge_platform.api.limits import RateLimiter
from knowledge_platform.chat import ChatService, NotFoundError
from knowledge_platform.contracts import (
    ChatRequest,
    ChatResponse,
    Conversation,
    DomainInfo,
    FeedbackRequest,
    Identity,
    LLMError,
    Role,
    SectionView,
)
from knowledge_platform.contracts.admin import IngestionRunView, ReviewRequestView
from knowledge_platform.observability.logging import request_id as log_request_id
from knowledge_platform.observability.metrics import (
    CHAT_REJECTED,
    CHATS_IN_FLIGHT,
    HTTP_LATENCY,
    HTTP_REQUESTS,
    LLM_ERRORS,
)

log = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"


class ErrorCode:
    INVALID_REQUEST = "invalid_request"
    UNAUTHENTICATED = "unauthenticated"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    TOO_LARGE = "too_large"
    RATE_LIMITED = "rate_limited"
    BUSY = "busy"
    LLM_UNAVAILABLE = "llm_unavailable"
    DATABASE_UNAVAILABLE = "database_unavailable"
    INTERNAL = "internal_error"


HTTP_CODES = {
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.FORBIDDEN,
    413: ErrorCode.TOO_LARGE,
    429: ErrorCode.RATE_LIMITED,
    503: ErrorCode.BUSY,
}


class Health(BaseModel):
    status: str
    database: bool | None = None
    llm: str | None = None


def create_app(service: ChatService, authenticator: Authenticator | None = None) -> FastAPI:
    settings = service.settings
    app = FastAPI(title="Knowledge platform API", version="0.4.0")
    auth = authenticator or authenticator_from(settings)
    limiter = RateLimiter(settings.rate_limit_per_minute)
    chat_slots = threading.BoundedSemaphore(settings.max_concurrent_chats)

    def get_service() -> ChatService:
        return service

    def get_identity(request: Request) -> Identity:
        """The only place identity and role come from (ADR-016)."""
        try:
            return auth.identify(request.headers)
        except AuthError as exc:
            raise HTTPException(401, str(exc)) from None

    def require(role: Role) -> Callable[[Identity], Identity]:
        def check(identity: Annotated[Identity, Depends(get_identity)]) -> Identity:
            if RANK[identity.role] < RANK[role]:
                raise HTTPException(403, f"needs role '{role}'")
            return identity

        return check

    Service = Annotated[ChatService, Depends(get_service)]
    CurrentIdentity = Annotated[Identity, Depends(get_identity)]
    Curator = Annotated[Identity, Depends(require(Role.CURATOR))]
    Admin = Annotated[Identity, Depends(require(Role.ADMIN))]

    @app.middleware("http")
    async def request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            request.state.request_id = uuid.UUID(request.headers.get(REQUEST_ID_HEADER, ""))
        except ValueError:
            request.state.request_id = uuid.uuid4()
        log_request_id.set(str(request.state.request_id))
        size = request.headers.get("content-length")
        response: Response
        if size and (not size.isdigit() or int(size) > settings.max_request_bytes):
            response = _error(request, 413, ErrorCode.TOO_LARGE, "request body too large")
        else:
            response = await _call(request, call_next)
        response.headers[REQUEST_ID_HEADER] = str(request.state.request_id)
        return response

    async def _call(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("unhandled error (request %s)", request.state.request_id)
            response = _error(request, 500, ErrorCode.INTERNAL, "internal error")
        route = getattr(request.scope.get("route"), "path", "unmatched")  # template: no ids
        HTTP_REQUESTS.labels(route, str(response.status_code)).inc()
        HTTP_LATENCY.labels(route).observe(time.perf_counter() - started)
        return response

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, exc: NotFoundError) -> JSONResponse:
        return _error(request, 404, ErrorCode.NOT_FOUND, str(exc))

    @app.exception_handler(LLMError)
    async def llm_down(request: Request, exc: LLMError) -> JSONResponse:
        LLM_ERRORS.inc()
        log.warning("LLM error (request %s): %s", request.state.request_id, exc)
        return _error(request, 503, ErrorCode.LLM_UNAVAILABLE, "The answer service is unavailable.")

    @app.exception_handler(OperationalError)
    async def database_down(request: Request, exc: OperationalError) -> JSONResponse:
        log.warning("database error (request %s): %s", request.state.request_id, exc.orig)
        return _error(
            request, 503, ErrorCode.DATABASE_UNAVAILABLE, "The service is temporarily unavailable."
        )

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        return _error(request, 422, ErrorCode.INVALID_REQUEST, problems)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        code = HTTP_CODES.get(exc.status_code, ErrorCode.INVALID_REQUEST)
        return _error(request, exc.status_code, code, str(exc.detail))

    @app.get("/health/live")
    def live() -> Health:
        return Health(status="ok")

    @app.get("/health/ready")
    def ready(service: Service, response: Response) -> Health:
        try:
            with service.sessions() as session:
                session.execute(text("SELECT 1"))
            database = True
        except Exception:
            database = False
        if not database:
            response.status_code = 503
        return Health(
            status="ok" if database else "unavailable",
            database=database,
            llm=f"{service.settings.llm}: {service.settings.llm_model}",
        )

    @app.get("/api/v1/domains")
    def domains(service: Service, _: CurrentIdentity) -> list[DomainInfo]:
        return service.domain_infos()

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/api/v1/chat")
    def chat(
        body: ChatRequest, request: Request, service: Service, identity: CurrentIdentity
    ) -> ChatResponse:
        if not limiter.allow(identity.user_id):
            CHAT_REJECTED.labels("rate_limit").inc()
            raise HTTPException(429, "too many questions; wait a minute")
        if not chat_slots.acquire(timeout=settings.chat_queue_seconds):
            CHAT_REJECTED.labels("busy").inc()
            raise HTTPException(503, "the assistant is busy; try again shortly")
        try:
            with CHATS_IN_FLIGHT.track_inprogress():
                return service.chat(body, identity, request.state.request_id)
        finally:
            chat_slots.release()

    @app.get("/api/v1/conversations/{conversation_id}")
    def conversation(
        conversation_id: uuid.UUID, service: Service, identity: CurrentIdentity
    ) -> Conversation:
        return service.conversation(conversation_id, identity)

    @app.get("/api/v1/domains/{domain_id}/sections/{section_id}")
    def section(
        domain_id: str, section_id: uuid.UUID, service: Service, _: CurrentIdentity
    ) -> SectionView:
        return service.section(domain_id, section_id)

    @app.post("/api/v1/feedback", status_code=204)
    def feedback(body: FeedbackRequest, service: Service, identity: CurrentIdentity) -> None:
        service.feedback(body, identity)

    # --- admin: separate prefix, role checked on every route ----------------------------

    @app.get("/api/v1/admin/review-requests")
    def review_requests(
        service: Service, _: Curator, status: Literal["open", "closed"] = "open"
    ) -> list[ReviewRequestView]:
        return service.review_requests(status)

    @app.post("/api/v1/admin/review-requests/{request_id}/close", status_code=204)
    def close_review_request(request_id: uuid.UUID, service: Service, _: Curator) -> None:
        service.close_review_request(request_id)

    @app.get("/api/v1/admin/ingestion-runs")
    def ingestion_runs(service: Service, _: Admin) -> list[IngestionRunView]:
        return service.ingestion_runs()

    return app


def _error(request: Request, status: int, code: str, message: str) -> JSONResponse:
    request_id = str(getattr(request.state, "request_id", ""))
    return JSONResponse(
        {"error": {"code": code, "message": message, "request_id": request_id}},
        status_code=status,
    )
