"""Provider contract. Adapters translate this to one vendor's wire format."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

from ..capabilities import Capability

Role = Literal["system", "user", "assistant", "tool"]
EndpointKind = Literal["local", "remote", "custom"]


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
        self.code = code
        self.retryable = retryable
        self.upstream_status = upstream_status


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
