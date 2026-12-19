"""Native Google Gemini API adapter (generateContent / streamGenerateContent).

Uses the API key in the `x-goog-api-key` header (never in a URL or error message) and translates
JARVIS messages to Gemini `contents`/`parts`, including inline image attachments for vision.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
from collections.abc import AsyncIterator, Mapping
from typing import Any
from urllib.parse import quote, urlsplit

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

ADAPTER_VERSION = "1.0.0"
_ADAPTER_TYPE = "gemini"
MAX_RETRY_PAYLOAD_BYTES = 64 * 1024
_RETRY_STATUSES = frozenset({429})
_MAX_BACKOFF_SECONDS = 2.0


class GeminiProvider:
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
        if self._base_url.endswith("/openai"):
            raise ValueError(
                "gemini base_url must be the native API root "
                "(for example https://generativelanguage.googleapis.com/v1beta), not /openai"
            )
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
        return capabilities_for(
            self._capability_overrides.get(model_id),
            ADAPTER_VERSION,
            implemented={"streaming", "vision"},
            unverified=CAPABILITY_NAMES,
        )

    def _headers(self) -> dict[str, str]:
        headers = {"content-type": "application/json"}
        if self._api_key:
            headers["x-goog-api-key"] = self._api_key
        return headers

    def _model_url(self, model: str, method: str) -> str:
        model_id = model.removeprefix("models/")
        return f"{self._base_url}/models/{quote(model_id, safe='-._~')}:{method}"

    def _payload(self, request: ChatRequest) -> dict[str, Any]:
        system_parts: list[dict[str, str]] = []
        contents: list[dict[str, Any]] = []
        for message in request.messages:
            if message.role == "system":
                system_parts.append({"text": message.content})
                continue
            role = "model" if message.role == "assistant" else "user"
            parts: list[dict[str, Any]] = [{"text": message.content}]
            for image in message.images:
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": image.mime_type,
                            "data": image.data,
                        }
                    }
                )
            contents.append({"role": role, "parts": parts})
        payload: dict[str, Any] = {"contents": contents}
        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}
        generation: dict[str, Any] = {}
        if request.temperature is not None:
            generation["temperature"] = request.temperature
        if request.max_tokens is not None:
            generation["maxOutputTokens"] = request.max_tokens
        if generation:
            payload["generationConfig"] = generation
        return payload

    async def chat(self, request: ChatRequest) -> ChatResponse:
        response = await self._post_with_retry(request)
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError(f"{self.name}: provider returned a malformed response") from exc
        if not isinstance(data, dict):
            raise ProviderError(f"{self.name}: provider returned a malformed response")
        content = _text_from_response(data)
        if content is None:
            raise ProviderError(f"{self.name}: provider returned a malformed response")
        return ChatResponse(
            provider=self.name,
            model=str(data.get("modelVersion") or request.model),
            content=content,
            usage=_gateway_usage(_usage(data), request, content),
        )

    async def _post_with_retry(self, request: ChatRequest) -> httpx.Response:
        payload = self._payload(request)
        url = self._model_url(request.model, "generateContent")
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            attempt = 0
            while True:
                try:
                    response = await client.post(url, json=payload, headers=self._headers())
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

                # Upstream bodies/headers are untrusted and may echo secrets: status only.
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
        payload = self._payload(request)
        url = self._model_url(request.model, "streamGenerateContent")
        model = request.model
        usage: dict[str, int] = {}
        text_parts: list[str] = []
        try:
            async with (
                httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client,
                client.stream(
                    "POST",
                    url,
                    params={"alt": "sse"},
                    json=payload,
                    headers=self._headers(),
                ) as response,
            ):
                if response.status_code >= 400:
                    raise ProviderError(
                        f"{self.name}: upstream returned HTTP {response.status_code}",
                        code="provider_unavailable",
                        retryable=response.status_code in {408, 429}
                        or response.status_code >= 500,
                        upstream_status=response.status_code,
                    )
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[len("data:") :].strip()
                    if data == "[DONE]":
                        break
                    chunk = _json_object(data)
                    if chunk is None:
                        raise ProviderError(
                            f"{self.name}: provider returned a malformed response"
                        )
                    model = str(chunk.get("modelVersion") or model)
                    usage = _usage(chunk) or usage
                    text = _text_from_response(chunk, allow_empty=True)
                    if text:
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
        yield ChatStreamEvent(
            delta="",
            usage=_gateway_usage(usage, request, "".join(text_parts)),
            model=model,
        )


def _text_from_response(data: Mapping[str, Any], *, allow_empty: bool = False) -> str | None:
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return None
    first = candidates[0]
    if not isinstance(first, Mapping):
        return None
    content = first.get("content")
    if not isinstance(content, Mapping):
        return None
    parts = content.get("parts")
    if not isinstance(parts, list):
        return None
    texts: list[str] = []
    for part in parts:
        if isinstance(part, Mapping) and isinstance(part.get("text"), str):
            texts.append(part["text"])
    if not texts and not allow_empty:
        return None
    return "".join(texts)


def _usage(data: Mapping[str, Any]) -> dict[str, int]:
    raw = data.get("usageMetadata")
    if not isinstance(raw, Mapping):
        return {}
    mapping = {
        "promptTokenCount": "prompt_tokens",
        "candidatesTokenCount": "completion_tokens",
        "totalTokenCount": "total_tokens",
        "cachedContentTokenCount": "cached_tokens",
        "thoughtsTokenCount": "reasoning_tokens",
    }
    return {
        target: value
        for source, target in mapping.items()
        if isinstance((value := raw.get(source)), int)
    }


def _gateway_usage(
    reported: dict[str, int], request: ChatRequest, completion: str
) -> dict[str, int]:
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
