"""OpenAI-compatible adapter.

Covers OpenAI, Azure-compatible gateways, Ollama (/v1), LM Studio, vLLM,
llama.cpp server, OpenRouter and most local runtimes: one HTTP shape, many vendors.
"""

from __future__ import annotations

from typing import Any

import httpx

from .base import ChatRequest, ChatResponse, ProviderError

_MAX_ERROR_BODY = 300


class OpenAICompatibleProvider:
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str | None = None,
        models: tuple[str, ...] | list[str] = (),
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        self.name = name
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._models = list(models)
        self._timeout = timeout
        self._transport = transport

    def models(self) -> list[str]:
        return list(self._models)

    def _headers(self) -> dict[str, str]:
        headers = {"content-type": "application/json"}
        if self._api_key:
            headers["authorization"] = f"Bearer {self._api_key}"
        return headers

    async def chat(self, request: ChatRequest) -> ChatResponse:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport
            ) as client:
                response = await client.post(
                    f"{self._base_url}/chat/completions",
                    json=payload,
                    headers=self._headers(),
                )
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.name}: request timed out after {self._timeout:g}s") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name}: {type(exc).__name__}") from exc

        if response.status_code >= 400:
            body = response.text[:_MAX_ERROR_BODY]
            raise ProviderError(f"{self.name}: HTTP {response.status_code}: {body}")

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.name}: malformed response from provider") from exc

        if not isinstance(content, str):
            raise ProviderError(f"{self.name}: malformed response from provider")

        usage = data.get("usage") or {}
        return ChatResponse(
            provider=self.name,
            model=str(data.get("model") or request.model),
            content=content,
            usage={k: v for k, v in usage.items() if isinstance(k, str) and isinstance(v, int)},
        )
