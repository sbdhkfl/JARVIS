"""OpenAI-compatible adapter.

Covers OpenAI, Azure-compatible gateways, Ollama (/v1), LM Studio, vLLM,
llama.cpp server, OpenRouter and most local runtimes: one HTTP shape, many vendors.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
from collections.abc import AsyncIterator, Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..capabilities import CAPABILITY_NAMES, Capability, capabilities_for
from ..urls import safe_endpoint_host, validate_base_url
from .base import (
    ChatRequest,
    ChatResponse,
    ChatStreamEvent,
    EndpointKind,
    ProviderDescriptor,
    ProviderError,
)

ADAPTER_VERSION = "1.1.0"
_ADAPTER_TYPE = "openai_compatible"
# Above this size a retry would re-send the user's whole conversation: size is a real limit.
MAX_RETRY_PAYLOAD_BYTES = 64 * 1024
# 429 is transient upstream pressure; the caller's Idempotency-Key makes a retry safe.
_RETRY_STATUSES = frozenset({429})
_MAX_BACKOFF_SECONDS = 2.0


class OpenAICompatibleProvider:
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str | None = None,
        models: tuple[str, ...] | list[str] = (),
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
        capability_overrides: Mapping[str, Mapping[str, bool | None]] | None = None,
        display_name: str | None = None,
        max_retries: int = 1,
        retry_backoff: float = 0.25,
    ) -> None:
        self.name = name
        self._base_url = validate_base_url(base_url)
        self._api_key = api_key
        self._models = list(models)
        self._timeout = timeout
        self._transport = transport
        self._capability_overrides = capability_overrides or {}
        self._display_name = display_name
        self._endpoint_kind: EndpointKind = _endpoint_kind(self._base_url)
        self._max_retries = max(0, max_retries)
        self._retry_backoff = max(0.0, retry_backoff)

    def models(self) -> list[str]:
        return list(self._models)

    def descriptor(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            provider_id=self.name,
            provider_type=_ADAPTER_TYPE,
            adapter_version=ADAPTER_VERSION,
            display_name=self._display_name,
            endpoint_kind=self._endpoint_kind,
            endpoint_host=safe_endpoint_host(self._base_url),
        )

    def capabilities(self, model_id: str) -> dict[str, Capability]:
        # Streaming is implemented here (`stream_chat`): supported, but only `reported` until a
        # real vendor stream is observed. Every other capability is unimplemented and equally
        # unproven against a vendor, so none of them is presented as `verified` (ADR-008).
        return capabilities_for(
            self._capability_overrides.get(model_id),
            ADAPTER_VERSION,
            implemented={"streaming", "vision"},
            unverified=CAPABILITY_NAMES,
        )

    def _headers(self) -> dict[str, str]:
        headers = {"content-type": "application/json"}
        if self._api_key:
            headers["authorization"] = f"Bearer {self._api_key}"
        return headers

    async def chat(self, request: ChatRequest) -> ChatResponse:
        response = await self._post_with_retry(self._chat_payload(request))
        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(
                f"{self.name}: provider returned a malformed response"
            ) from exc

        if not isinstance(content, str):
            raise ProviderError(f"{self.name}: provider returned a malformed response")

        return ChatResponse(
            provider=self.name,
            model=str(data.get("model") or request.model),
            content=content,
            usage=_gateway_usage(_usage(data), request, content),
        )

    def _chat_payload(self, request: ChatRequest) -> dict[str, Any]:
        messages: list[dict[str, Any]] = []
        for message in request.messages:
            if not message.images:
                messages.append({"role": message.role, "content": message.content})
                continue
            parts: list[dict[str, Any]] = [{"type": "text", "text": message.content}]
            for image in message.images:
                parts.append(
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{image.mime_type};base64,{image.data}",
                        },
                    }
                )
            messages.append({"role": message.role, "content": parts})
        payload: dict[str, Any] = {"model": request.model, "messages": messages}
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        return payload

    async def _post_with_retry(self, payload: dict[str, Any]) -> httpx.Response:
        """POST, retrying only what is known to be transient (429) and small enough to re-send."""
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            attempt = 0
            while True:
                try:
                    response = await client.post(
                        f"{self._base_url}/chat/completions",
                        json=payload,
                        headers=self._headers(),
                    )
                except httpx.TimeoutException as exc:
                    raise ProviderError(
                        f"{self.name}: request timed out", code="timed_out", retryable=True
                    ) from exc
                except httpx.HTTPError as exc:
                    raise ProviderError(
                        f"{self.name}: transport error ({type(exc).__name__})",
                        code="provider_unavailable",
                        retryable=True,
                    ) from exc

                if response.status_code < 400:
                    return response

                # Upstream bodies and headers are untrusted and may echo prompts, account ids
                # or secrets: only the status is surfaced.
                status = response.status_code
                can_retry = (
                    attempt < self._max_retries
                    and status in _RETRY_STATUSES
                    and len(response.request.content) <= MAX_RETRY_PAYLOAD_BYTES
                )
                if not can_retry:
                    raise ProviderError(
                        f"{self.name}: upstream returned HTTP {status}",
                        code="provider_unavailable",
                        retryable=status in {408, 429} or status >= 500,
                        upstream_status=status,
                    )
                attempt += 1
                await asyncio.sleep(min(self._retry_backoff * (2**attempt), _MAX_BACKOFF_SECONDS))

    async def stream_chat(self, request: ChatRequest) -> AsyncIterator[ChatStreamEvent]:
        """Yield one delta per upstream chunk, then a final event with aggregated usage."""
        payload = {**self._chat_payload(request), "stream": True}
        # Usage in the final chunk is opt-in on the OpenAI wire format.
        payload["stream_options"] = {"include_usage": True}

        model = request.model
        usage: dict[str, int] = {}
        text_parts: list[str] = []
        try:
            async with (
                httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client,
                client.stream(
                    "POST",
                    f"{self._base_url}/chat/completions",
                    json=payload,
                    headers=self._headers(),
                ) as response,
            ):
                if response.status_code >= 400:
                    # Read nothing of the body: only the status is safe to surface.
                    raise ProviderError(
                        f"{self.name}: upstream returned HTTP {response.status_code}",
                        code="provider_unavailable",
                        retryable=response.status_code in {408, 429}
                        or response.status_code >= 500,
                        upstream_status=response.status_code,
                    )
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue  # comments, keepalives, blank separators
                    data = line[len("data:") :].strip()
                    if data == "[DONE]":
                        break
                    chunk = _json_object(data)
                    if chunk is None:
                        raise ProviderError(
                            f"{self.name}: provider returned a malformed response"
                        )
                    model = str(chunk.get("model") or model)
                    usage = _usage(chunk) or usage
                    choices = chunk.get("choices") or []
                    delta = (choices[0] or {}).get("delta") if choices else None
                    text = (delta or {}).get("content")
                    if isinstance(text, str) and text:
                        text_parts.append(text)
                        yield ChatStreamEvent(delta=text)
        except ProviderError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderError(
                f"{self.name}: request timed out", code="timed_out", retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"{self.name}: transport error ({type(exc).__name__})",
                code="provider_unavailable",
                retryable=True,
            ) from exc
        # The end marker carries the aggregated usage (empty dict when the gateway omits it).
        yield ChatStreamEvent(
            delta="",
            usage=_gateway_usage(usage, request, "".join(text_parts)),
            model=model,
        )


def _usage(data: Mapping[str, Any]) -> dict[str, int]:
    usage = data.get("usage") or {}
    return {k: v for k, v in usage.items() if isinstance(k, str) and isinstance(v, int)}


def _gateway_usage(
    reported: dict[str, int], request: ChatRequest, completion: str
) -> dict[str, int]:
    """Prefer what the gateway reported, per field; label anything we had to estimate."""
    if "prompt_tokens" in reported and "completion_tokens" in reported:
        return reported
    prompt_tokens, _ = request.estimate_tokens()
    merged = dict(reported)
    if "prompt_tokens" not in reported and prompt_tokens:
        merged["prompt_tokens_estimated"] = prompt_tokens
    if "completion_tokens" not in reported and completion:
        merged["completion_tokens_estimated"] = -(-len(completion) // 4)
    return merged


def _json_object(data: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(data)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _endpoint_kind(base_url: str) -> EndpointKind:
    host = (urlsplit(base_url).hostname or "").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return "local"
    try:
        if ipaddress.ip_address(host).is_loopback:
            return "local"
    except ValueError:
        pass
    return "remote"
