from __future__ import annotations

import json

import httpx
import pytest
from jarvis.providers.base import ChatRequest, Message, ProviderError
from jarvis.providers.openai_compat import (
    MAX_RETRY_PAYLOAD_BYTES,
    OpenAICompatibleProvider,
)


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
    # A gateway that reports only totals gets clearly-labelled estimates beside them (T-104).
    assert result.usage["total_tokens"] == 7
    assert result.usage["prompt_tokens_estimated"] == 1
    assert result.usage["completion_tokens_estimated"] == 2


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
        return httpx.Response(401, text="invalid api key sk-live-SENTINEL")

    with pytest.raises(ProviderError, match="HTTP 401") as caught:
        await make_provider(handler).chat(request())

    assert caught.value.upstream_status == 401
    assert caught.value.retryable is False
    assert "sk-live-SENTINEL" not in str(caught.value)


async def test_server_error_is_retryable() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="overloaded")

    with pytest.raises(ProviderError) as caught:
        await make_provider(handler).chat(request())

    assert caught.value.retryable is True
    assert caught.value.code == "provider_unavailable"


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

def test_loopback_endpoint_is_local() -> None:
    provider = OpenAICompatibleProvider("p", "http://127.0.0.1:11434/v1", models=("m",))
    descriptor = provider.descriptor()
    assert descriptor.endpoint_kind == "local"
    assert descriptor.endpoint_host == "127.0.0.1:11434"


def test_public_endpoint_is_remote() -> None:
    provider = OpenAICompatibleProvider("p", "https://api.openai.com/v1")
    assert provider.descriptor().endpoint_kind == "remote"


def test_descriptor_never_contains_credentials() -> None:
    provider = OpenAICompatibleProvider("p", "https://api.example.com/v1", api_key="sk-secret-value")
    assert "sk-secret-value" not in str(provider.descriptor())


def test_capabilities_default_to_adapter_limits() -> None:
    provider = OpenAICompatibleProvider("p", "http://localhost/v1", models=("m",))
    capabilities = provider.capabilities("m")
    # Streaming is implemented by the adapter: supported, yet reported rather than verified.
    assert capabilities["streaming"].supported is True
    assert capabilities["streaming"].evidence.source == "adapter_static"
    assert capabilities["streaming"].evidence.confidence == "reported"
    # Everything not implemented by the adapter stays false — reported, not vendor-verified.
    assert capabilities["vision"].supported is False
    assert capabilities["vision"].evidence.confidence == "reported"


def test_capability_override_is_marked_user_override() -> None:
    provider = OpenAICompatibleProvider(
        "p", "http://localhost/v1", models=("m",), capability_overrides={"m": {"streaming": False}}
    )
    capability = provider.capabilities("m")["streaming"]
    assert capability.supported is False
    assert capability.evidence.source == "user_override"

def test_adapter_rejects_credentials_in_base_url() -> None:
    with pytest.raises(ValueError, match="must not embed credentials"):
        OpenAICompatibleProvider("p", "https://user:sk-live-SENTINEL@api.example.com/v1")


def test_adapter_rejects_query_in_base_url() -> None:
    with pytest.raises(ValueError, match="query or fragment"):
        OpenAICompatibleProvider("p", "https://api.example.com/v1?token=sk-live-SENTINEL")


# ------------------------------------------------------------------ T-104: transient retry


def counting_provider(statuses: list[int], **kwargs) -> tuple[OpenAICompatibleProvider, dict]:
    calls: dict = {"count": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        status = statuses[min(calls["count"], len(statuses)) - 1]
        if status == 200:
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "recovered"}}], "model": "gpt-x"}
            )
        return httpx.Response(status, text="sk-live-SENTINEL must never be echoed")

    return make_provider(handler, retry_backoff=0.0, **kwargs), calls


async def test_transient_429_is_retried_once() -> None:
    provider, calls = counting_provider([429, 200])
    result = await provider.chat(request())
    assert calls["count"] == 2
    assert result.content == "recovered"


async def test_retry_gives_up_after_the_configured_attempts() -> None:
    provider, calls = counting_provider([429, 429, 429])
    with pytest.raises(ProviderError) as caught:
        await provider.chat(request())
    assert calls["count"] == 2  # one retry by default
    assert caught.value.upstream_status == 429
    assert caught.value.retryable is True
    assert "sk-live-SENTINEL" not in str(caught.value)


async def test_server_error_is_not_retried() -> None:
    # 5xx may have reached the model already: replaying it could double-bill or double-act.
    provider, calls = counting_provider([500, 200])
    with pytest.raises(ProviderError) as caught:
        await provider.chat(request())
    assert calls["count"] == 1
    assert caught.value.retryable is True


async def test_client_error_is_not_retried_and_not_retryable() -> None:
    provider, calls = counting_provider([400, 200])
    with pytest.raises(ProviderError) as caught:
        await provider.chat(request())
    assert calls["count"] == 1
    assert caught.value.retryable is False


async def test_retry_can_be_disabled() -> None:
    provider, calls = counting_provider([429, 200], max_retries=0)
    with pytest.raises(ProviderError):
        await provider.chat(request())
    assert calls["count"] == 1


async def test_oversized_payload_is_not_retried() -> None:
    # Re-sending a huge conversation costs as much as the failure: size is a real limit.
    provider, calls = counting_provider([429, 200])
    big = ChatRequest(
        model="gpt-x",
        messages=[Message(role="user", content="x" * (MAX_RETRY_PAYLOAD_BYTES + 1))],
    )
    with pytest.raises(ProviderError):
        await provider.chat(big)
    assert calls["count"] == 1


async def test_retry_keeps_the_same_headers_and_body() -> None:
    bodies: list = []

    def handler(req: httpx.Request) -> httpx.Response:
        bodies.append((json.loads(req.content), req.headers.get("authorization")))
        if len(bodies) == 1:
            return httpx.Response(429)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    provider = make_provider(handler, retry_backoff=0.0)
    await provider.chat(request())
    assert len(bodies) == 2
    assert bodies[0] == bodies[1]
    assert bodies[0][1] == "Bearer sk-test"


# ------------------------------------------------------------------ T-104: token estimate


async def test_missing_usage_is_recorded_as_a_labelled_estimate() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "12345678"}}]})

    result = await make_provider(handler).chat(request())
    assert result.usage == {"prompt_tokens_estimated": 1, "completion_tokens_estimated": 2}
    assert "prompt_tokens" not in result.usage  # an estimate never claims to be a measurement


async def test_reported_usage_always_wins_over_estimates() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "hello"}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 3},
            },
        )

    result = await make_provider(handler).chat(request())
    assert result.usage == {"prompt_tokens": 11, "completion_tokens": 3}


def test_token_estimate_is_cheap_and_monotonic() -> None:
    small = ChatRequest(model="m", messages=[Message(role="user", content="a" * 40)])
    large = ChatRequest(model="m", messages=[Message(role="user", content="a" * 400)])
    assert small.estimate_tokens()[0] == 10
    assert large.estimate_tokens()[0] > small.estimate_tokens()[0]
