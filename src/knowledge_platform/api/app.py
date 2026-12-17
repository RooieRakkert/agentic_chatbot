"""The HTTP API (blueprint §15). Thin: validation, identity, error mapping; logic is in ChatService.

Every error has the same body, with a stable machine-readable code:
    {"error": {"code": "not_found", "message": "...", "request_id": "..."}}
"""

import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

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

log = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"


class ErrorCode:
    INVALID_REQUEST = "invalid_request"
    UNAUTHENTICATED = "unauthenticated"
    NOT_FOUND = "not_found"
    LLM_UNAVAILABLE = "llm_unavailable"
    INTERNAL = "internal_error"


class Health(BaseModel):
    status: str
    database: bool | None = None
    llm: str | None = None


def get_identity(
    x_user_id: Annotated[str | None, Header()] = None,
    x_user_role: Annotated[str | None, Header()] = None,
) -> Identity:
    """Development stub (ADR pending, Phase 6 brings real auth): identity from headers.

    The role is only ever read here, never from the request body or the prompt.
    """
    if not x_user_id:
        raise HTTPException(401, "missing X-User-Id header")
    try:
        return Identity(user_id=x_user_id, role=Role(x_user_role or Role.USER))
    except ValueError:
        raise HTTPException(401, "invalid identity headers") from None


def create_app(service: ChatService) -> FastAPI:
    app = FastAPI(title="Knowledge platform API", version="0.3.0")

    def get_service() -> ChatService:
        return service

    Service = Annotated[ChatService, Depends(get_service)]
    CurrentIdentity = Annotated[Identity, Depends(get_identity)]

    @app.middleware("http")
    async def request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            request.state.request_id = uuid.UUID(request.headers.get(REQUEST_ID_HEADER, ""))
        except ValueError:
            request.state.request_id = uuid.uuid4()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("unhandled error (request %s)", request.state.request_id)
            response = _error(request, 500, ErrorCode.INTERNAL, "internal error")
        response.headers[REQUEST_ID_HEADER] = str(request.state.request_id)
        return response

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, exc: NotFoundError) -> JSONResponse:
        return _error(request, 404, ErrorCode.NOT_FOUND, str(exc))

    @app.exception_handler(LLMError)
    async def llm_down(request: Request, exc: LLMError) -> JSONResponse:
        log.warning("LLM error (request %s): %s", request.state.request_id, exc)
        return _error(request, 503, ErrorCode.LLM_UNAVAILABLE, "The answer service is unavailable.")

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        return _error(request, 422, ErrorCode.INVALID_REQUEST, problems)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        code = ErrorCode.UNAUTHENTICATED if exc.status_code == 401 else ErrorCode.INVALID_REQUEST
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

    @app.post("/api/v1/chat")
    def chat(
        body: ChatRequest, request: Request, service: Service, identity: CurrentIdentity
    ) -> ChatResponse:
        return service.chat(body, identity, request.state.request_id)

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

    return app


def _error(request: Request, status: int, code: str, message: str) -> JSONResponse:
    request_id = str(getattr(request.state, "request_id", ""))
    return JSONResponse(
        {"error": {"code": code, "message": message, "request_id": request_id}},
        status_code=status,
    )
