"""Provider contract. Adapters translate this to one vendor's wire format."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

from ..capabilities import Capability

Role = Literal["system", "user", "assistant", "tool"]
EndpointKind = Literal["local", "remote", "custom"]
_PROVIDER_ERROR_CODES = frozenset({"provider_unavailable", "timed_out"})


@dataclass(frozen=True)
class ProviderDescriptor:
    """Safe, client-visible description of a provider connection. Never contains credentials."""

    provider_id: str
    provider_type: str
    adapter_version: str
    display_name: str | None = None
    endpoint_kind: EndpointKind = "custom"
    endpoint_host: str | None = None
    status: Literal["configured", "unavailable"] = "configured"


@dataclass(frozen=True)
class ImageAttachment:
    """Base64-encoded image sent to a vision-capable model (never logged)."""

    mime_type: str
    data: str


@dataclass(frozen=True)
class Message:
    role: Role
    content: str
    images: tuple[ImageAttachment, ...] = ()


@dataclass(frozen=True)
class ChatRequest:
    model: str
    messages: list[Message]
    temperature: float | None = None
    max_tokens: int | None = None

    def estimate_tokens(self) -> tuple[int, int]:
        """(estimated prompt tokens, estimated output tokens); 0 means 'not provided'.

        A cheap 4-characters-per-token heuristic, so an adapter can record an honest
        `prompt_tokens_estimated` when a gateway reports no usage (T-104). Never exact.
        """
        characters = sum(len(message.content) for message in self.messages)
        prompt = -(-characters // 4)
        output = self.max_tokens or 0
        return prompt, output


@dataclass(frozen=True)
class ChatResponse:
    provider: str
    model: str
    content: str
    usage: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class ChatStreamEvent:
    """One streamed delta. The final event has an empty delta and the aggregated usage."""

    delta: str = ""
    usage: dict[str, int] = field(default_factory=dict)
    model: str | None = None


class ProviderError(RuntimeError):
    """A provider call failed.

    The message must be safe for API responses, events and logs: it carries the provider
    name, a stable category and (at most) the upstream HTTP status. Raw upstream bodies and
    headers are never included.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "provider_unavailable",
        retryable: bool = False,
        upstream_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code if isinstance(code, str) and code in _PROVIDER_ERROR_CODES else "provider_unavailable"
        self.retryable = retryable if isinstance(retryable, bool) else False
        self.upstream_status = (
            upstream_status
            if isinstance(upstream_status, int) and 100 <= upstream_status <= 599
            else None
        )


@runtime_checkable
class Provider(Protocol):
    name: str

    def models(self) -> list[str]:
        """Models this provider is configured to serve (no network call)."""

    def descriptor(self) -> ProviderDescriptor:
        """Safe identity and endpoint summary for /providers."""

    def capabilities(self, model_id: str) -> dict[str, Capability]:
        """Per-model capability records with evidence."""

    async def chat(self, request: ChatRequest) -> ChatResponse: ...

    def stream_chat(self, request: ChatRequest) -> AsyncIterator[ChatStreamEvent]:
        """Yield deltas. Called only for models whose `streaming` capability is `true`."""
