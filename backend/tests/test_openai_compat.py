from __future__ import annotations

import json

import httpx
import pytest

from jarvis.providers.base import ChatRequest, Message, ProviderError
from jarvis.providers.openai_compat import OpenAICompatibleProvider


def make_provider(handler, **kwargs) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        name="openai",
        base_url="https://api.example.com/v1",
        api_key="sk-test",
        models=("gpt-x",),
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def request() -> ChatRequest:
    return ChatRequest(
        model="gpt-x",
        messages=[Message(role="user", content="hi")],
        temperature=0.2,
        max_tokens=16,
    )


async def test_successful_chat_maps_request_and_response() -> None:
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = json.loads(req.content)
        return httpx.Response(
            200,
            json={
                "model": "gpt-x-2026",
                "choices": [{"message": {"role": "assistant", "content": "hello"}}],
                "usage": {"total_tokens": 7},
            },
        )

    result = await make_provider(handler).chat(request())

    assert seen["url"] == "https://api.example.com/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-test"
    assert seen["body"]["model"] == "gpt-x"
    assert seen["body"]["messages"] == [{"role": "user", "content": "hi"}]
    assert seen["body"]["temperature"] == 0.2
    assert seen["body"]["max_tokens"] == 16
    assert result.content == "hello"
    assert result.model == "gpt-x-2026"
    assert result.provider == "openai"
    assert result.usage == {"total_tokens": 7}


async def test_no_api_key_means_no_authorization_header() -> None:
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["auth"] = req.headers.get("authorization")
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    provider = OpenAICompatibleProvider(
        "local",
        "http://localhost:11434/v1",
        transport=httpx.MockTransport(handler),
    )
    await provider.chat(request())

    assert seen["auth"] is None


async def test_optional_sampling_fields_omitted_when_none() -> None:
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    await make_provider(handler).chat(
        ChatRequest(model="gpt-x", messages=[Message(role="user", content="hi")])
    )

    assert "temperature" not in seen["body"]
    assert "max_tokens" not in seen["body"]


async def test_http_error_becomes_provider_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="invalid api key")

    with pytest.raises(ProviderError, match="HTTP 401"):
        await make_provider(handler).chat(request())


async def test_timeout_becomes_provider_error() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=req)

    with pytest.raises(ProviderError, match="timed out"):
        await make_provider(handler, timeout=5).chat(request())


async def test_connection_error_becomes_provider_error() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    with pytest.raises(ProviderError, match="ConnectError"):
        await make_provider(handler).chat(request())


async def test_malformed_json_becomes_provider_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    with pytest.raises(ProviderError, match="malformed response"):
        await make_provider(handler).chat(request())


async def test_empty_choices_becomes_provider_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    with pytest.raises(ProviderError, match="malformed response"):
        await make_provider(handler).chat(request())


async def test_models_returns_configured_list() -> None:
    provider = OpenAICompatibleProvider("p", "http://localhost/v1", models=("a", "b"))
    assert provider.models() == ["a", "b"]


def test_invalid_base_url_rejected() -> None:
    with pytest.raises(ValueError, match="http"):
        OpenAICompatibleProvider("p", "localhost:1234")
