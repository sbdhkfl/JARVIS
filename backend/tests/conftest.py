from __future__ import annotations

from typing import Any

import pytest
from jarvis.api import create_app
from jarvis.capabilities import Capability, capabilities_for
from jarvis.config import Settings
from jarvis.providers.base import (
    ChatRequest,
    ChatResponse,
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
    ) -> None:
        self.name = name
        self._models = list(models)
        self._reply = reply
        self._error = error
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
        return capabilities_for(None, "0.0.0")

    async def chat(self, request: ChatRequest) -> ChatResponse:
        self.calls.append(request)
        if self._error:
            raise ProviderError(self._error)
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
