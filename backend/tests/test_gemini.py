from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from jarvis.providers.base import ChatRequest, ChatStreamEvent, Message, ProviderError
from jarvis.providers.gemini import GeminiProvider


def make_provider(handler, **kwargs) -> GeminiProvider:
    return GeminiProvider(
        name="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="gem-secret-SENTINEL",
        models=("gemini-test",),
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def request(model: str = "gemini-test") -> ChatRequest:
    return ChatRequest(
        model=model,
        messages=[
            Message(role="system", content="be concise"),
            Message(role="user", content="hello"),
            Message(role="assistant", content="hi"),
            Message(role="user", content="again"),
        ],
        temperature=0.3,
        max_tokens=32,
    )


async def test_chat_maps_request_and_response() -> None:
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["key"] = req.headers.get("x-goog-api-key")
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = json.loads(req.content)
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-test-001",
                "candidates": [{"content": {"parts": [{"text": "hello "}, {"text": "world"}]}}],
                "usageMetadata": {
                    "promptTokenCount": 9,
                    "candidatesTokenCount": 2,
                    "totalTokenCount": 11,
                },
            },
        )

    result = await make_provider(handler).chat(request())

    assert seen["url"] == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent"
    )
    assert "gem-secret-SENTINEL" not in seen["url"]
    assert seen["key"] == "gem-secret-SENTINEL"
    assert seen["auth"] is None
    assert seen["body"]["contents"] == [
        {"role": "user", "parts": [{"text": "hello"}]},
        {"role": "model", "parts": [{"text": "hi"}]},
        {"role": "user", "parts": [{"text": "again"}]},
    ]
    assert seen["body"]["systemInstruction"] == {"parts": [{"text": "be concise"}]}
    assert seen["body"]["generationConfig"] == {"temperature": 0.3, "maxOutputTokens": 32}
    assert result.provider == "gemini"
    assert result.model == "gemini-test-001"
    assert result.content == "hello world"
    assert result.usage == {
        "prompt_tokens": 9,
        "completion_tokens": 2,
        "total_tokens": 11,
    }


async def test_models_prefix_is_not_doubled() -> None:
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    await make_provider(handler).chat(request("models/gemini-test"))
    assert seen["url"].endswith("/models/gemini-test:generateContent")


async def test_optional_generation_fields_omitted() -> None:
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    await make_provider(handler).chat(
        ChatRequest(model="gemini-test", messages=[Message(role="user", content="hi")])
    )
    assert "generationConfig" not in seen["body"]
    assert "systemInstruction" not in seen["body"]


async def test_missing_usage_is_labelled_as_estimate() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    result = await make_provider(handler).chat(request())
    assert "prompt_tokens" not in result.usage
    assert result.usage["prompt_tokens_estimated"] > 0
    assert result.usage["completion_tokens_estimated"] == 1


async def test_http_error_is_safe_and_typed() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="bad key gem-secret-SENTINEL")

    with pytest.raises(ProviderError, match="HTTP 401") as caught:
        await make_provider(handler, max_retries=0).chat(request())

    assert caught.value.upstream_status == 401
    assert caught.value.retryable is False
    assert "gem-secret-SENTINEL" not in str(caught.value)


async def test_429_is_retried_once() -> None:
    calls = {"count": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, text="busy")
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    result = await make_provider(handler, retry_backoff=0).chat(request())
    assert result.content == "ok"
    assert calls["count"] == 2


@pytest.mark.parametrize(
    "payload",
    [
        {"candidates": []},
        {"candidates": [{"content": {"parts": []}}]},
        {"candidates": [{"content": {"parts": [{"notText": "x"}]}}]},
        {"promptFeedback": {"blockReason": "SAFETY"}},
    ],
)
async def test_malformed_or_blocked_response_is_safe(payload: dict) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    with pytest.raises(ProviderError, match="malformed response"):
        await make_provider(handler).chat(request())


async def test_timeout_and_transport_error_are_typed() -> None:
    def timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=req)

    with pytest.raises(ProviderError, match="timed out") as caught:
        await make_provider(timeout, timeout=1).chat(request())
    assert caught.value.code == "timed_out"

    def connect(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    with pytest.raises(ProviderError, match="ConnectError") as caught:
        await make_provider(connect).chat(request())
    assert caught.value.code == "provider_unavailable"


def sse_provider(lines: list[str], status: int = 200) -> GeminiProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/models/gemini-test:streamGenerateContent")
        assert request.url.params.get("alt") == "sse"
        assert request.headers.get("x-goog-api-key") == "gem-secret-SENTINEL"
        return httpx.Response(status, text="".join(f"{line}\n" for line in lines))

    return make_provider(handler)


def collect(provider: GeminiProvider, model: str = "gemini-test") -> list[ChatStreamEvent]:
    async def run() -> list[ChatStreamEvent]:
        return [event async for event in provider.stream_chat(request(model))]

    return asyncio.run(run())


def test_stream_parses_chunks_and_final_usage() -> None:
    provider = sse_provider(
        [
            ": keepalive",
            'data: {"modelVersion":"gemini-test-001","candidates":[{"content":{"parts":[{"text":"Hel"}]}}]}',
            "",
            'data: {"candidates":[{"content":{"parts":[{"text":"lo"}]}}]}',
            'data: {"candidates":[],"usageMetadata":{"promptTokenCount":4,"candidatesTokenCount":2}}',
            "data: [DONE]",
            'data: {"candidates":[{"content":{"parts":[{"text":"ignored"}]}}]}',
        ]
    )
    events = collect(provider)
    assert "".join(event.delta for event in events) == "Hello"
    assert events[-1].delta == ""
    assert events[-1].model == "gemini-test-001"
    assert events[-1].usage == {"prompt_tokens": 4, "completion_tokens": 2}


def test_stream_rejects_malformed_chunk() -> None:
    provider = sse_provider(['data: {"candidates": [', "data: [DONE]"])
    with pytest.raises(ProviderError, match="malformed"):
        collect(provider)


@pytest.mark.parametrize(("status", "retryable"), [(500, True), (429, True), (400, False)])
def test_stream_http_error_is_safe(status: int, retryable: bool) -> None:
    provider = sse_provider(["gem-secret-SENTINEL echoed"], status=status)
    with pytest.raises(ProviderError) as caught:
        collect(provider)
    assert caught.value.upstream_status == status
    assert caught.value.retryable is retryable
    assert "gem-secret-SENTINEL" not in str(caught.value)


def test_no_api_key_means_no_key_header() -> None:
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["key"] = req.headers.get("x-goog-api-key")
        return httpx.Response(200, text='data: {"candidates":[{"content":{"parts":[{"text":"x"}]}}]}\n')

    provider = GeminiProvider(
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta",
        models=("gemini-test",),
        transport=httpx.MockTransport(handler),
    )
    collect(provider)
    assert seen["key"] is None


def test_descriptor_and_capabilities_are_safe() -> None:
    provider = make_provider(lambda _: httpx.Response(200))
    descriptor = provider.descriptor()
    assert descriptor.provider_type == "gemini"
    assert descriptor.endpoint_kind == "remote"
    assert "gem-secret-SENTINEL" not in str(descriptor)
    assert provider.models() == ["gemini-test"]
    capabilities = provider.capabilities("gemini-test")
    assert capabilities["streaming"].supported is True
    assert capabilities["streaming"].evidence.source == "adapter_static"
    assert capabilities["vision"].supported is True


def test_validation_rejects_openai_compat_url_and_bad_urls() -> None:
    with pytest.raises(ValueError, match="native API root"):
        GeminiProvider(
            "gemini",
            "https://generativelanguage.googleapis.com/v1beta/openai",
        )
    with pytest.raises(ValueError, match="must not embed credentials"):
        GeminiProvider("gemini", "https://user:gem-secret-SENTINEL@example.com/v1beta")
    with pytest.raises(ValueError, match="query or fragment"):
        GeminiProvider("gemini", "https://generativelanguage.googleapis.com/v1beta?key=x")
