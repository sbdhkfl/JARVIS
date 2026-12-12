"""Provider contract. Adapters translate this to one vendor's wire format."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


@dataclass(frozen=True)
class ChatRequest:
    model: str
    messages: list[Message]
    temperature: float | None = None
    max_tokens: int | None = None


@dataclass(frozen=True)
class ChatResponse:
    provider: str
    model: str
    content: str
    usage: dict[str, int] = field(default_factory=dict)


class ProviderError(RuntimeError):
    """A provider call failed. Message is safe to show to the user."""


@runtime_checkable
class Provider(Protocol):
    name: str

    def models(self) -> list[str]:
        """Models this provider is configured to serve (no network call)."""

    async def chat(self, request: ChatRequest) -> ChatResponse: ...
