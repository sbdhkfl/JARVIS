"""HTTP + WebSocket API.

Two surfaces, on purpose:
- `/api/v1/*`   versioned API: error envelope, provider/model descriptors, and run lifecycle.
- `/health`, `/providers`, `/chat`, `/ws/events`   legacy routes, kept unchanged so
  existing clients do not break; they will be deprecated on a documented schedule.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import secrets
import sys
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from pathlib import Path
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
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.requests import HTTPConnection
from starlette.responses import Response

from . import __version__
from .config import (
    ConfigError,
    ProviderConfig,
    Settings,
    load_settings,
    validate_provider_configs,
)
from .errors import (
    V1_PREFIX,
    ApiError,
    api_error_handler,
    http_error_handler,
    provider_failure_message,
    validation_error_handler,
)
from .events import EventBus
from .limits import (
    MAX_IMAGE_CHARS,
    MAX_IMAGES_PER_MESSAGE,
    MAX_MESSAGE_CHARS,
    MAX_MESSAGES,
    MAX_MODEL_ID_CHARS,
    MAX_REQUIRED_CAPABILITIES,
    MAX_TOTAL_CHARS,
    MAX_TOTAL_IMAGE_CHARS,
    MAX_TOTAL_IMAGES,
)
from .providers.base import ChatRequest as ProviderChatRequest
from .providers.base import (
    ImageAttachment,
    Message,
    Provider,
    ProviderDescriptor,
    ProviderError,
)
from .providers.registry import (
    ProviderRegistry,
    UnknownProvider,
    build_provider,
    build_registry_from_configs,
)
from .providers.store import load_provider_configs, save_provider_configs
from .routing import CapabilityError, ModelRouter, RouterError
from .runs import TERMINAL_STATES, RunError, RunStore
from .security import (
    WS_EVENTS_PROTOCOL,
    WS_TICKET_PREFIX,
    LocalRequestLimiter,
    LocalSecurityMiddleware,
    WebSocketTicketStore,
)
from .storage import SqliteStore, StoreError

log = logging.getLogger("jarvis.api")

_CORRELATION_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9._~-]{8,128}$")
_WEB_INDEX = Path(__file__).resolve().parent / "web" / "index.html"


def _dashboard_html() -> str:
    candidates = [_WEB_INDEX]
    meipass = getattr(sys, "_MEIPASS", None)
    if isinstance(meipass, str):
        candidates.append(Path(meipass) / "jarvis" / "web" / "index.html")
    for candidate in candidates:
        try:
            return candidate.read_text(encoding="utf-8")
        except OSError:
            continue
    raise ApiError("not_found", "dashboard is unavailable", 404)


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


class RunContentPart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["text"]
    text: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class RunImage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mime_type: Literal["image/png", "image/jpeg", "image/webp"]
    data: str = Field(min_length=16, max_length=MAX_IMAGE_CHARS)


class RunMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant", "tool"]
    content: list[RunContentPart] = Field(min_length=1, max_length=50)
    images: list[RunImage] = Field(default_factory=list, max_length=MAX_IMAGES_PER_MESSAGE)

    @model_validator(mode="after")
    def _images_only_on_user_messages(self) -> RunMessage:
        if self.images and self.role != "user":
            raise ValueError("images are only allowed on user messages")
        return self


class RunOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temperature: float | None = Field(default=None, ge=0, le=2)
    max_output_tokens: int | None = Field(default=None, gt=0)


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["chat"] = "chat"
    session_id: str | None = Field(default=None, max_length=MAX_MODEL_ID_CHARS)
    provider_id: str | None = Field(default=None, max_length=MAX_MODEL_ID_CHARS)
    model_id: str | None = Field(default=None, max_length=MAX_MODEL_ID_CHARS)
    messages: list[RunMessage] = Field(min_length=1, max_length=MAX_MESSAGES)
    options: RunOptions = Field(default_factory=RunOptions)
    required_capabilities: list[str] = Field(
        default_factory=list, max_length=MAX_REQUIRED_CAPABILITIES
    )
    # Only "disabled" is accepted today: a request field can never grant itself tools.
    tool_policy: Literal["disabled"] = "disabled"
    # Ask for token-by-token `run.delta` events (T-101); the model must support `streaming`.
    stream: bool = False

    @model_validator(mode="after")
    def _within_budget_and_consistent(self) -> RunIn:
        total = sum(len(part.text) for m in self.messages for part in m.content)
        if total > MAX_TOTAL_CHARS:
            raise ValueError(f"total message content exceeds {MAX_TOTAL_CHARS} characters")
        image_count = sum(len(m.images) for m in self.messages)
        if image_count > MAX_TOTAL_IMAGES:
            raise ValueError(f"too many message images (max {MAX_TOTAL_IMAGES})")
        image_chars = sum(len(img.data) for m in self.messages for img in m.images)
        if image_chars > MAX_TOTAL_IMAGE_CHARS:
            raise ValueError("total image payload is too large")
        if self.session_id is not None:
            raise ValueError("session_id is not supported until session ownership is implemented")
        if self.provider_id and not self.model_id:
            raise ValueError("provider_id requires model_id")
        return self


class ConversationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Bounded separately so an oversized message is a 422 here, not a runaway file.
    role: Literal["system", "user", "assistant", "tool"]
    content: str = Field(min_length=1, max_length=MAX_TOTAL_CHARS)


class ProviderSettingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    type: Literal["openai_compatible", "gemini"] = "openai_compatible"
    base_url: str = Field(min_length=1, max_length=2048)
    api_key: str | None = Field(default=None, max_length=8192)
    clear_api_key: bool = False
    models: list[str] = Field(default_factory=list, max_length=200)
    display_name: str | None = Field(default=None, max_length=200)
    capabilities: dict[str, dict[str, bool | None]] = Field(default_factory=dict)


class ProviderSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    providers: list[ProviderSettingIn] = Field(max_length=100)


class RunOut(BaseModel):
    run_id: str
    state: str
    events_url: str
    cancel_url: str
    provider_id: str | None = None
    model_id: str | None = None
    created_at: str
    started_at: str | None = None
    ended_at: str | None = None
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    events: list[dict[str, Any]] = Field(default_factory=list)


def _run_out(run: Any) -> RunOut:
    base = f"{V1_PREFIX}/runs/{run.run_id}"
    return RunOut(
        run_id=run.run_id,
        state=run.state,
        events_url=f"{base}/events",
        cancel_url=f"{base}/cancel",
        provider_id=run.provider_id,
        model_id=run.model_id,
        created_at=run.created_at,
        started_at=run.started_at,
        ended_at=run.ended_at,
        result=run.result,
        error=run.error,
        # The snapshot carries the replay, so a streamed answer is readable after the fact.
        events=[dict(event) for event in run.events],
    )


def _fingerprint(body: RunIn) -> str:
    return hashlib.sha256(body.model_dump_json().encode()).hexdigest()


def _public_provider_setting(cfg: ProviderConfig) -> dict[str, Any]:
    return {
        "name": cfg.name,
        "type": cfg.provider_type,
        "base_url": cfg.base_url,
        "models": list(cfg.models),
        "display_name": cfg.display_name,
        "has_api_key": bool(cfg.api_key),
    }


def create_app(
    settings: Settings | None = None,
    providers: Iterable[Provider] | None = None,
    database_file: str | None = None,
    providers_file: str | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    providers_file = providers_file if providers_file is not None else settings.providers_file
    provider_configs = list(settings.providers)
    if providers is None and providers_file and Path(providers_file).exists():
        try:
            provider_configs = list(load_provider_configs(providers_file))
        except ConfigError as exc:
            log.error("saved provider settings were ignored: %s", exc)
    if providers is not None:
        registry = ProviderRegistry(providers)
    else:
        try:
            registry = build_registry_from_configs(provider_configs, settings)
        except ValueError as exc:
            raise ConfigError(f"invalid provider configuration: {exc}") from None
    router = ModelRouter(registry, settings)
    bus = EventBus()
    # In-memory SQLite when no file is given (tests); production always passes a file.
    storage = SqliteStore(database_file or ":memory:")
    storage.migrate()
    runs = RunStore(storage)
    runs.recover()
    limiter = LocalRequestLimiter(
        requests_per_minute=settings.requests_per_minute,
        max_concurrent_requests=settings.max_concurrent_requests,
    )
    ws_tickets = WebSocketTicketStore()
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

    async def retention_sweep_once() -> int:
        return storage.evict(
            settings.retention_runs_days,
            settings.retention_messages_days,
            settings.retention_sessions_days,
        )

    async def retention_loop() -> None:
        while True:
            await asyncio.sleep(settings.retention_sweep_hours * 3600)
            try:
                removed = await retention_sweep_once()
                log.info("retention removed %d row(s)", removed)
            except StoreError as exc:
                log.error("retention sweep failed: %s", exc)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        log.info("jarvis core started with %d provider(s)", len(registry))
        try:
            await retention_sweep_once()
        except StoreError as exc:
            log.error("retention sweep failed: %s", exc)
        sweeper = asyncio.create_task(retention_loop())
        try:
            yield
        finally:
            sweeper.cancel()

    app = FastAPI(title="JARVIS", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.registry = registry
    app.state.router = router
    app.state.event_bus = bus
    app.state.run_store = runs
    app.state.storage = storage
    app.state.local_request_limiter = limiter
    app.state.websocket_tickets = ws_tickets
    app.add_middleware(LocalSecurityMiddleware, limiter=limiter)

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

    # ------------------------------------------------------------------ local dashboard

    @app.get("/", include_in_schema=False)
    async def dashboard() -> Response:
        html = _dashboard_html()
        return Response(
            content=html,
            media_type="text/html; charset=utf-8",
            headers={"cache-control": "no-store"},
        )

    # ------------------------------------------------------------------ legacy (unversioned)

    @app.get("/health")
    async def health() -> dict[str, object]:
        return {
            "status": "ok",
            "version": __version__,
            "providers": [p.name for p in registry.all()],
            "event_subscribers": bus.subscriber_count,
        }

    # ------------------------------------------------------------------ conversations (T-102)

    def _session_or_404(session_id: str) -> dict[str, Any]:
        session = storage.get_session(session_id)
        if session is None:
            raise ApiError("not_found", f"unknown conversation: {session_id}", 404)
        return session

    @app.post("/conversations", status_code=201, dependencies=[Depends(require_client)])
    async def create_conversation(body: ConversationIn) -> dict[str, Any]:
        session_id = storage.create_session(body.title)
        return _session_or_404(session_id)

    @app.get("/conversations", dependencies=[Depends(require_client)])
    async def list_conversations(limit: int = 50, offset: int = 0) -> dict[str, Any]:
        limit = max(1, min(limit, 200))
        offset = max(0, offset)
        try:
            sessions, total = storage.list_sessions(limit, offset)
        except StoreError as exc:
            raise ApiError("provider_unavailable", "storage is unavailable", 503) from exc
        return {"items": sessions, "total": total, "limit": limit, "offset": offset}

    @app.get("/conversations/{session_id}", dependencies=[Depends(require_client)])
    async def get_conversation(session_id: str) -> dict[str, Any]:
        return _session_or_404(session_id)

    @app.patch("/conversations/{session_id}", dependencies=[Depends(require_client)])
    async def rename_conversation(session_id: str, body: ConversationIn) -> dict[str, Any]:
        _session_or_404(session_id)
        storage.rename_session(session_id, body.title)
        return _session_or_404(session_id)

    @app.delete("/conversations/{session_id}", status_code=204, dependencies=[Depends(require_client)])
    async def delete_conversation(session_id: str) -> Response:
        _session_or_404(session_id)
        storage.delete_session(session_id)  # messages go with it (ON DELETE CASCADE)
        return Response(status_code=204)

    @app.post(
        "/conversations/{session_id}/messages",
        status_code=201,
        dependencies=[Depends(require_client)],
    )
    async def add_message(session_id: str, body: MessageIn) -> dict[str, Any]:
        try:
            return storage.add_message(session_id, body.role, body.content)
        except KeyError:
            raise ApiError("not_found", f"unknown conversation: {session_id}", 404) from None
        except StoreError as exc:
            raise ApiError("provider_unavailable", "storage is unavailable", 503) from exc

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
        protocols = websocket.scope.get("subprotocols", [])
        ticket_protocols = [
            protocol[len(WS_TICKET_PREFIX) :]
            for protocol in protocols
            if protocol.startswith(WS_TICKET_PREFIX)
        ]
        has_browser_ticket = (
            WS_EVENTS_PROTOCOL in protocols
            and len(ticket_protocols) == 1
            and ws_tickets.consume(ticket_protocols[0], websocket.client.host if websocket.client else "")
        )
        if not client_token_ok(websocket) and not has_browser_ticket:
            await websocket.close(code=4401)
            return
        await websocket.accept(
            subprotocol=WS_EVENTS_PROTOCOL if WS_EVENTS_PROTOCOL in protocols else None
        )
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
        try:
            storage.schema_version()
            storage_status = "ok"
        except StoreError:
            ready = False
            storage_status = "unavailable"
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
                "storage": {"status": storage_status},
            },
        }

    @v1.get("/providers", dependencies=[Depends(require_client)])
    async def v1_providers() -> list[ProviderDescriptor]:
        return [provider.descriptor() for provider in registry.all()]

    @v1.get("/events", dependencies=[Depends(require_client)])
    async def v1_events_replay(request: Request) -> list[dict[str, Any]]:
        """Run events survived from earlier runs, oldest first; `Last-Event-ID` (or the query
        parameter) skips what the client already saw, so a reconnect after a restart works."""
        after = request.headers.get("last-event-id") or request.query_params.get("after")
        return storage.recent_events(after, 500)

    @v1.post("/ws-ticket", dependencies=[Depends(require_client)])
    async def v1_ws_ticket(request: Request, response: Response) -> dict[str, Any]:
        peer = request.client.host if request.client else ""
        ticket = ws_tickets.issue(peer)
        response.headers["cache-control"] = "no-store"
        return {
            "ticket": ticket,
            "expires_in": 30,
            "events_subprotocol": WS_EVENTS_PROTOCOL,
            "ticket_subprotocol": f"{WS_TICKET_PREFIX}{ticket}",
        }

    @v1.get("/provider-settings", dependencies=[Depends(require_client)])
    async def v1_provider_settings() -> list[dict[str, Any]]:
        return [_public_provider_setting(cfg) for cfg in provider_configs]

    @v1.put("/provider-settings", dependencies=[Depends(require_client)])
    async def v1_update_provider_settings(body: ProviderSettingsIn) -> list[dict[str, Any]]:
        nonlocal provider_configs, registry, router
        existing = {cfg.name: cfg for cfg in provider_configs}
        raw_items: list[dict[str, Any]] = []
        for item in body.providers:
            raw: dict[str, Any] = {
                "name": item.name,
                "type": item.type,
                "base_url": item.base_url,
                "models": item.models,
            }
            previous = existing.get(item.name)
            if item.clear_api_key or item.api_key == "":
                raw["api_key"] = None
            elif item.api_key is not None:
                raw["api_key"] = item.api_key
            elif previous is not None and previous.api_key is not None:
                raw["api_key"] = previous.api_key
            if item.display_name is not None:
                raw["display_name"] = item.display_name
            if item.capabilities:
                raw["capabilities"] = item.capabilities
            elif previous is not None and previous.capabilities:
                raw["capabilities"] = previous.capabilities
            raw_items.append(raw)
        try:
            configs = list(validate_provider_configs(raw_items))
            new_providers = [build_provider(cfg, settings) for cfg in configs]
        except ConfigError as exc:
            raise ApiError("invalid_request", str(exc), 400) from None
        except ValueError as exc:
            raise ApiError("invalid_request", str(exc), 400) from None
        try:
            save_provider_configs(providers_file, configs)
        except ConfigError as exc:
            raise ApiError("provider_unavailable", str(exc), 503) from None
        provider_configs = configs
        registry = ProviderRegistry(new_providers)
        router = ModelRouter(registry, settings)
        app.state.registry = registry
        app.state.router = router
        log.info("provider settings updated: %d provider(s)", len(registry))
        return [_public_provider_setting(cfg) for cfg in provider_configs]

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

    @v1.post("/runs", status_code=202, dependencies=[Depends(require_client)])
    async def v1_start_run(body: RunIn, request: Request, response: Response) -> RunOut:
        key = request.headers.get("idempotency-key", "")
        if not _IDEMPOTENCY_KEY.match(key):
            raise ApiError(
                "invalid_request",
                "Idempotency-Key header is required: 8-128 characters of A-Z a-z 0-9 . _ ~ -",
                400,
            )
        if len(registry) == 0:
            raise ApiError("provider_unavailable", "no model providers are configured", 503)

        reference = None
        if body.provider_id and body.model_id:
            reference = f"{body.provider_id}/{body.model_id}"
        elif body.model_id:
            reference = body.model_id
        required = list(body.required_capabilities)
        if body.stream and "streaming" not in required:
            required.append("streaming")
        try:
            # allow_guess: a capability-aware request may narrow an ambiguous bare model to the
            # provider that supports the capability (ADR-014); never a guess without one.
            provider, model_id = router.resolve(
                reference, required, allow_guess=bool(required)
            )
        except CapabilityError as exc:
            raise ApiError(exc.code, str(exc), 400) from None
        except RouterError as exc:
            raise ApiError("invalid_request", str(exc), 400) from None

        messages = [
            Message(
                role=m.role,
                content="".join(part.text for part in m.content),
                images=tuple(
                    ImageAttachment(mime_type=image.mime_type, data=image.data)
                    for image in m.images
                ),
            )
            for m in body.messages
        ]
        try:
            run, created = runs.start(
                idempotency_key=key,
                request_fingerprint=_fingerprint(body),
                provider=provider,
                model_id=model_id,
                messages=messages,
                temperature=body.options.temperature,
                max_output_tokens=body.options.max_output_tokens,
                correlation_id=request.state.correlation_id,
                timeout=settings.request_timeout,
                stream=body.stream,
            )
        except RunError as exc:
            raise ApiError(exc.code, exc.message, exc.status_code) from None

        out = _run_out(run)
        response.headers["location"] = out.events_url.removesuffix("/events")
        if not created:
            response.headers["idempotent-replay"] = "true"
        return out

    @v1.get("/runs/{run_id}", dependencies=[Depends(require_client)])
    async def v1_get_run(run_id: str) -> RunOut:
        try:
            return _run_out(runs.get(run_id))
        except RunError as exc:
            raise ApiError(exc.code, exc.message, exc.status_code) from None

    @v1.get("/runs/{run_id}/events", dependencies=[Depends(require_client)])
    async def v1_run_events(run_id: str, request: Request) -> StreamingResponse:
        try:
            run = runs.get(run_id)
        except RunError as exc:
            raise ApiError(exc.code, exc.message, exc.status_code) from None

        async def stream() -> AsyncIterator[str]:
            index = 0
            # Resume after the last event the client saw (closes K-19); only kept events exist.
            last_seen = request.headers.get("last-event-id", "").strip()
            kept = {event.get("event_id"): position for position, event in enumerate(run.events)}
            if last_seen in kept:
                index = kept[last_seen] + 1
            while True:
                event = await run.wait_for_event(index, 15.0)
                if event is None:
                    yield ": keepalive\n\n"
                    continue
                yield (
                    f"id: {event['event_id']}\n"
                    f"event: {event['type']}\n"
                    f"data: {json.dumps(event)}\n\n"
                )
                index += 1
                if run.state in TERMINAL_STATES and index >= len(run.events):
                    break

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"cache-control": "no-cache", "x-accel-buffering": "no"},
        )

    @v1.post("/runs/{run_id}/cancel", status_code=202, dependencies=[Depends(require_client)])
    async def v1_cancel_run(run_id: str) -> RunOut:
        try:
            return _run_out(await runs.cancel(run_id))
        except RunError as exc:
            raise ApiError(exc.code, exc.message, exc.status_code) from None

    app.include_router(v1)
    return app


app = create_app(database_file=load_settings().database_file)




