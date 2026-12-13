from __future__ import annotations

import os

# The app module builds its uvicorn instance at import time; tests do not provision a token.
os.environ.setdefault("JARVIS_DEV", "1")

import asyncio
from collections.abc import AsyncIterator, Mapping
from typing import Any

import pytest
from jarvis.api import create_app
from jarvis.capabilities import Capability, test_only_capabilities
from jarvis.config import Settings
from jarvis.providers.base import (
    ChatRequest,
    ChatResponse,
    ChatStreamEvent,
    ProviderDescriptor,
    ProviderError,
)


class FakeProvider:
    """In-memory provider: exercises the real API path without any network."""

    def __init__(
        self,
        name: str = "fake",
        models: tuple[str, ...] = ("fake-1",),
        reply: str | None = None,
        error: str | None = None,
        error_code: str = "provider_unavailable",
        raises: BaseException | None = None,
        delay: float = 0.0,
        capability_overrides: Mapping[str, Mapping[str, bool | None]] | None = None,
    ) -> None:
        self.name = name
        self._models = list(models)
        self._reply = reply
        self._error = error
        self._error_code = error_code
        self._raises = raises
        self._delay = delay
        self._capability_overrides = capability_overrides or {}
        self.calls: list[ChatRequest] = []

    def models(self) -> list[str]:
        return list(self._models)

    def descriptor(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            provider_id=self.name,
            provider_type="fake",
            adapter_version="0.0.0",
            endpoint_kind="local",
        )

    def capabilities(self, model_id: str) -> dict[str, Capability]:
        return test_only_capabilities(
            self._capability_overrides.get(model_id), "0.0.0", implemented={"streaming"}
        )

    async def stream_chat(self, request: ChatRequest) -> AsyncIterator[ChatStreamEvent]:
        self.calls.append(request)
        text = self._reply or f"echo: {request.messages[-1].content}"
        for word in text.split(" "):
            yield ChatStreamEvent(delta=word + " ")
        yield ChatStreamEvent(delta="", usage={"total_tokens": 3}, model=request.model)

    async def chat(self, request: ChatRequest) -> ChatResponse:
        self.calls.append(request)
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._raises is not None:
            raise self._raises
        if self._error:
            raise ProviderError(self._error, code=self._error_code)
        return ChatResponse(
            provider=self.name,
            model=request.model,
            content=self._reply or f"echo: {request.messages[-1].content}",
            usage={"total_tokens": 3},
        )


@pytest.fixture
def fake_provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def settings() -> Settings:
    return Settings()


@pytest.fixture
def app(settings: Settings, fake_provider: FakeProvider) -> Any:
    return create_app(settings=settings, providers=[fake_provider])
