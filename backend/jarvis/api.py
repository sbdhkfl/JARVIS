"""HTTP + WebSocket API.

Two surfaces, on purpose:
- `/api/v1/*`   target contract (docs/api/v1.md): error envelope, provider/model descriptors.
- `/health`, `/providers`, `/chat`, `/ws/events`   legacy scaffold routes, kept unchanged so
  existing clients do not break; they will be deprecated on a documented schedule.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from typing import Any, Literal
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, model_validator
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.requests import HTTPConnection
from starlette.responses import Response

from . import __version__
from .config import Settings, load_settings
from .errors import (
    V1_PREFIX,
    ApiError,
    api_error_handler,
    http_error_handler,
    provider_failure_message,
    validation_error_handler,
)
from .events import EventBus
from .providers.base import ChatRequest as ProviderChatRequest
from .providers.base import Message, Provider, ProviderDescriptor, ProviderError
from .providers.registry import ProviderRegistry, UnknownProvider, build_registry
from .routing import ModelRouter, RouterError

log = logging.getLogger("jarvis.api")

MAX_MESSAGES = 200
MAX_MESSAGE_CHARS = 100_000
MAX_TOTAL_CHARS = 400_000
_CORRELATION_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class ChatIn(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)
    model: str | None = Field(default=None, max_length=200)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _total_payload_within_budget(self) -> ChatIn:
        total = sum(len(m.content) for m in self.messages)
        if total > MAX_TOTAL_CHARS:
            raise ValueError(f"total message content exceeds {MAX_TOTAL_CHARS} characters")
        return self


class ChatOut(BaseModel):
    content: str
    model: str
    provider: str
    usage: dict[str, int] = Field(default_factory=dict)


class ProviderOut(BaseModel):
    name: str
    models: list[str]


def create_app(
    settings: Settings | None = None,
    providers: Iterable[Provider] | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    registry = ProviderRegistry(providers) if providers is not None else build_registry(settings)
    router = ModelRouter(registry, settings)
    bus = EventBus()
    client_token = settings.client_token

    def client_token_ok(connection: HTTPConnection) -> bool:
        """True when no token is configured (local dev) or the bearer token matches."""
        if client_token is None:
            return True
        scheme, _, value = connection.headers.get("authorization", "").partition(" ")
        return scheme.lower() == "bearer" and secrets.compare_digest(value.strip(), client_token)

    def require_client(request: Request) -> None:
        if not client_token_ok(request):
            raise ApiError("unauthorized", "missing or invalid client token", 401)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        log.info("jarvis core started with %d provider(s)", len(registry))
        yield

    app = FastAPI(title="JARVIS", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.registry = registry
    app.state.router = router
    app.state.event_bus = bus

    @app.middleware("http")
    async def correlation_id_middleware(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        incoming = request.headers.get("x-correlation-id", "")
        request.state.correlation_id = incoming if _CORRELATION_ID.match(incoming) else uuid4().hex
        response = await call_next(request)
        response.headers["x-correlation-id"] = request.state.correlation_id
        return response

    app.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, http_error_handler)  # type: ignore[arg-type]

    # ------------------------------------------------------------------ legacy (unversioned)

    @app.get("/health")
    async def health() -> dict[str, object]:
        return {
            "status": "ok",
            "version": __version__,
            "providers": [p.name for p in registry.all()],
            "event_subscribers": bus.subscriber_count,
        }

    @app.get("/providers", response_model=list[ProviderOut], dependencies=[Depends(require_client)])
    async def list_providers() -> list[ProviderOut]:
        return [ProviderOut(name=p.name, models=p.models()) for p in registry.all()]

    @app.post("/chat", response_model=ChatOut, dependencies=[Depends(require_client)])
    async def chat(body: ChatIn) -> ChatOut:
        if len(registry) == 0:
            raise HTTPException(status_code=503, detail="no model providers are configured")
        try:
            provider, model = router.resolve(body.model)
        except RouterError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        request = ProviderChatRequest(
            model=model,
            messages=[Message(role=m.role, content=m.content) for m in body.messages],
            temperature=body.temperature,
            max_tokens=body.max_tokens,
        )
        try:
            response = await provider.chat(request)
        except ProviderError as exc:
            # Only stable, sanitized fields reach the client and the event stream.
            bus.publish(
                "chat.failed",
                provider=provider.name,
                model=model,
                code=exc.code,
                retryable=exc.retryable,
                upstream_status=exc.upstream_status,
            )
            raise HTTPException(
                status_code=502, detail=provider_failure_message(provider.name, exc)
            ) from exc

        bus.publish(
            "chat.completed",
            provider=response.provider,
            model=response.model,
            usage=response.usage,
        )
        return ChatOut(
            content=response.content,
            model=response.model,
            provider=response.provider,
            usage=response.usage,
        )

    @app.websocket("/ws/events")
    async def ws_events(websocket: WebSocket) -> None:
        if not client_token_ok(websocket):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        async with bus.subscribe() as queue:
            try:
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=30.0)
                    except TimeoutError:
                        await websocket.send_json({"type": "keepalive"})
                        continue
                    await websocket.send_json(event.to_dict())
            except (WebSocketDisconnect, RuntimeError):
                return

    # ------------------------------------------------------------------ /api/v1

    v1 = APIRouter(prefix=V1_PREFIX)

    @v1.get("/health")
    async def v1_health() -> dict[str, Any]:
        ready = len(registry) > 0
        return {
            "status": "ok" if ready else "degraded",
            "version": __version__,
            "ready": ready,
            "subsystems": {
                "providers": {
                    "count": len(registry),
                    "status": "configured" if ready else "unconfigured",
                },
                "events": {
                    "subscribers": bus.subscriber_count,
                    "dropped": bus.dropped,
                },
            },
        }

    @v1.get("/providers", dependencies=[Depends(require_client)])
    async def v1_providers() -> list[ProviderDescriptor]:
        return [provider.descriptor() for provider in registry.all()]

    @v1.get("/models", dependencies=[Depends(require_client)])
    async def v1_models(provider_id: str | None = None) -> list[dict[str, Any]]:
        if provider_id is None:
            providers = registry.all()
        else:
            try:
                providers = [registry.get(provider_id)]
            except UnknownProvider:
                raise ApiError("not_found", f"unknown provider: {provider_id}", 404) from None
        return [
            {
                "provider_id": provider.descriptor().provider_id,
                "model_id": model_id,
                "capabilities": provider.capabilities(model_id),
            }
            for provider in providers
            for model_id in provider.models()
        ]

    app.include_router(v1)
    return app


app = create_app()




