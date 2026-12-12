"""HTTP + WebSocket API."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings, load_settings
from .events import EventBus
from .providers.base import ChatRequest as ProviderChatRequest
from .providers.base import Message, Provider, ProviderError
from .providers.registry import ProviderRegistry, build_registry
from .routing import ModelRouter, RouterError

log = logging.getLogger("jarvis.api")


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str = Field(min_length=1)


class ChatIn(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1)
    model: str | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, gt=0)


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

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        log.info("jarvis core started with %d provider(s)", len(registry))
        yield

    app = FastAPI(title="JARVIS", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.registry = registry
    app.state.router = router
    app.state.event_bus = bus

    def default_bus() -> EventBus:
        return bus

    @app.get("/health")
    async def health() -> dict[str, object]:
        return {
            "status": "ok",
            "version": __version__,
            "providers": [p.name for p in registry.all()],
            "event_subscribers": bus.subscriber_count,
        }

    @app.get("/providers", response_model=list[ProviderOut])
    async def list_providers() -> list[ProviderOut]:
        return [ProviderOut(name=p.name, models=p.models()) for p in registry.all()]

    @app.post("/chat", response_model=ChatOut)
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
            bus.publish("chat.failed", provider=provider.name, model=model, error=str(exc))
            raise HTTPException(status_code=502, detail=str(exc)) from exc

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
        await websocket.accept()
        async with bus.subscribe() as queue:
            try:
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=30.0)
                    except asyncio.TimeoutError:
                        await websocket.send_json({"type": "keepalive"})
                        continue
                    await websocket.send_json(event.to_dict())
            except (WebSocketDisconnect, RuntimeError):
                return

    return app


app = create_app()
