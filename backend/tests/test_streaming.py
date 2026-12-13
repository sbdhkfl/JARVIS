"""T-101: token streaming end to end — request flag, run.delta events, SSE and the adapter.

Contract rows: S-1…S-9 of docs/qa/PHASE1_ACCEPTANCE.md.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import httpx
import pytest
from conftest import FakeProvider
from fastapi.testclient import TestClient
from jarvis.api import create_app
from jarvis.config import Settings
from jarvis.providers.base import ChatRequest, ChatStreamEvent, Message, ProviderError
from jarvis.providers.openai_compat import OpenAICompatibleProvider

pytest_plugins = ["test_persistence"]  # reuses its `db_file` fixture: same path rules for both

KEY = {"idempotency-key": "stream-key-0001"}


def run_body(**overrides) -> dict:
    body = {
        "operation": "chat",
        "model_id": "fake-1",
        "messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        "required_capabilities": [],
        "tool_policy": "disabled",
        "stream": True,
    }
    body.update(overrides)
    return body


def wait_for_terminal(client: TestClient, run_id: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = client.get(f"/api/v1/runs/{run_id}").json()
        if state.get("state") in {"succeeded", "failed", "cancelled", "timed_out"}:
            return state
        time.sleep(0.02)
    raise AssertionError(f"run did not finish in time: {state}")


def deltas(state: dict) -> list[str]:
    return [event["data"]["delta"] for event in state["events"] if event["type"] == "run.delta"]


def make_app(provider: FakeProvider, **settings) -> TestClient:
    # Rate limiting is exercised in test_security; each case here needs a generous budget.
    settings.setdefault("requests_per_minute", 10_000)
    return TestClient(create_app(settings=Settings(**settings), providers=[provider]))


# ------------------------------------------------------------------ S-1 API surface


def test_stream_flag_is_off_by_default() -> None:
    provider = FakeProvider("fake", ("fake-1",))
    body = run_body()
    del body["stream"]
    with make_app(provider) as client:
        created = client.post("/api/v1/runs", json=body, headers=KEY)
        assert created.status_code == 202
        state = wait_for_terminal(client, created.json()["run_id"])

    assert state["state"] == "succeeded"
    assert deltas(state) == []
    assert state["result"]["content"] == "echo: hi"


def test_stream_flag_is_accepted_on_creation() -> None:
    with make_app(FakeProvider("fake", ("fake-1",), reply="ok")) as client:
        response = client.post("/api/v1/runs", json=run_body(), headers=KEY)

    assert response.status_code == 202
    assert response.json()["state"] in {"queued", "running", "succeeded"}


# ------------------------------------------------------------------ S-2 run.delta events


def test_streaming_run_emits_deltas_then_completes() -> None:
    provider = FakeProvider("fake", ("fake-1",), reply="hello brave world")
    with make_app(provider) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        assert created.status_code == 202
        state = wait_for_terminal(client, created.json()["run_id"])

    assert deltas(state) == ["hello ", "brave ", "world "]
    assert state["result"]["content"] == "".join(deltas(state))
    assert state["result"]["usage"] == {"total_tokens": 3}
    types = [event["type"] for event in state["events"]]
    assert types[0] == "run.started"
    assert types[-1] == "run.completed"
    assert "run.delta" not in types[types.index("run.completed") :]


def test_delta_events_are_unique_and_ordered() -> None:
    provider = FakeProvider("fake", ("fake-1",), reply="a b c d e")
    with make_app(provider) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        state = wait_for_terminal(client, created.json()["run_id"])

    events = [event for event in state["events"] if event["type"] == "run.delta"]
    assert len({event["event_id"] for event in events}) == len(events)
    assert len({event["schema_version"] for event in events}) == 1
    stamps = [event["occurred_at"] for event in events]
    assert stamps == sorted(stamps)


def test_snapshot_carries_the_event_replay() -> None:
    # Without a replay in `GET /runs/{id}`, a streamed answer would vanish once the SSE ends.
    provider = FakeProvider("fake", ("fake-1",), reply="one two")
    with make_app(provider) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        state = wait_for_terminal(client, created.json()["run_id"])
        after_restart = client.get(state["events_url"].removesuffix("/events")).json()

    assert after_restart["events"] == state["events"]
    assert all("event_id" in event and "schema_version" in event for event in state["events"])


# ------------------------------------------------------------------ S-3 SSE


def test_sse_delivers_deltas(app) -> None:
    provider = FakeProvider("fake", ("fake-1",), reply="one two")
    with make_app(provider) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY).json()
        stream = client.get(created["events_url"])

    assert stream.status_code == 200
    text = stream.text
    assert "event: run.delta" in text
    assert '"delta": "one "' in text
    assert "event: run.completed" in text
    assert text.index("event: run.delta") < text.index("event: run.completed")


def test_sse_resume_with_last_event_id_skips_seen_deltas() -> None:
    provider = FakeProvider("fake", ("fake-1",), reply="one two three")
    with make_app(provider) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY).json()
        state = wait_for_terminal(client, created["run_id"])
        first_delta = next(e for e in state["events"] if e["type"] == "run.delta")
        resumed = client.get(
            created["events_url"], headers={"Last-Event-ID": first_delta["event_id"]}
        )

    text = resumed.text
    assert '"delta": "one "' not in text
    assert '"delta": "two "' in text
    assert "event: run.completed" in text


def test_sse_and_result_agree_on_the_text() -> None:
    provider = FakeProvider("fake", ("fake-1",), reply="alpha beta gamma")
    with make_app(provider) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        state = wait_for_terminal(client, created.json()["run_id"])

    assert "".join(deltas(state)) == state["result"]["content"]


# ------------------------------------------------------------------ S-4 capability gate


def test_streaming_requires_the_streaming_capability() -> None:
    provider = FakeProvider(
        "plain", ("fake-1",), capability_overrides={"fake-1": {"streaming": False}}
    )
    with make_app(provider) as client:
        response = client.post("/api/v1/runs", json=run_body(), headers=KEY)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "capability_unsupported"
    assert provider.calls == []


def test_stream_flag_and_required_capability_do_not_conflict() -> None:
    with make_app(FakeProvider("fake", ("fake-1",), reply="ok")) as client:
        response = client.post(
            "/api/v1/runs", json=run_body(required_capabilities=["streaming"]), headers=KEY
        )
        assert response.status_code == 202
        state = wait_for_terminal(client, response.json()["run_id"])

    assert state["state"] == "succeeded"


def test_stream_flag_narrows_an_ambiguous_model() -> None:
    # ADR-014: a bare name shared by two providers resolves by capability, never by a guess.
    plain = FakeProvider(
        "plain", ("shared",), reply="plain", capability_overrides={"shared": {"streaming": False}}
    )
    streamer = FakeProvider("streamer", ("shared",), reply="streamed words")
    app = create_app(settings=Settings(), providers=[plain, streamer])
    with TestClient(app) as client:
        created = client.post("/api/v1/runs", json=run_body(model_id="shared"), headers=KEY)
        assert created.status_code == 202
        assert created.json()["provider_id"] == "streamer"
        state = wait_for_terminal(client, created.json()["run_id"])

    assert state["state"] == "succeeded"
    assert plain.calls == []


def test_non_streaming_request_keeps_ambiguity_an_error() -> None:
    app = create_app(
        settings=Settings(),
        providers=[FakeProvider("a", ("shared",)), FakeProvider("b", ("shared",))],
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/runs", json=run_body(model_id="shared", stream=False), headers=KEY
        )

    assert response.status_code == 400
    assert "advertised by several providers" in response.json()["error"]["message"]


# ------------------------------------------------------------------ S-5 failures


def test_stream_failure_keeps_what_was_already_streamed() -> None:
    class HalfStreamer(FakeProvider):
        async def stream_chat(self, request: ChatRequest):
            yield ChatStreamEvent(delta="partial ")
            raise ProviderError("upstream dropped", code="provider_unavailable", retryable=True)

    with make_app(HalfStreamer("half", ("fake-1",))) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        state = wait_for_terminal(client, created.json()["run_id"])

    assert state["state"] == "failed"
    assert state["error"]["code"] == "provider_unavailable"
    assert deltas(state) == ["partial "]
    assert state["result"] is None
    assert state["error"]["partial_content"] == "partial "

def test_stream_timeout_is_reported_as_timed_out() -> None:
    class Sluggish(FakeProvider):
        async def stream_chat(self, request: ChatRequest):
            await asyncio.sleep(10)
            yield ChatStreamEvent(delta="never")

    with make_app(Sluggish("slow", ("fake-1",)), request_timeout=0.2) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        state = wait_for_terminal(client, created.json()["run_id"], timeout=10.0)

    assert state["state"] == "timed_out"
    assert state["error"]["code"] == "timed_out"


def test_slow_but_steady_stream_is_not_cut_off() -> None:
    # The limit applies between chunks, so 5 chunks x 60 ms outlive a 200 ms total deadline.
    class Steady(FakeProvider):
        async def stream_chat(self, request: ChatRequest):
            for index in range(5):
                await asyncio.sleep(0.06)
                yield ChatStreamEvent(delta=str(index))

    with make_app(Steady("steady", ("fake-1",)), request_timeout=0.2) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        state = wait_for_terminal(client, created.json()["run_id"], timeout=10.0)

    assert state["state"] == "succeeded"
    assert "".join(deltas(state)) == "01234"


def test_streaming_adapter_exception_is_isolated_and_redacted() -> None:
    class Broken(FakeProvider):
        async def stream_chat(self, request: ChatRequest):
            raise RuntimeError("adapter bug with secret sk-live-SENTINEL")
            yield  # pragma: no cover - keeps this a generator

    with make_app(Broken("broken", ("fake-1",))) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        state = wait_for_terminal(client, created.json()["run_id"])

    assert state["state"] == "failed"
    assert "sk-live-SENTINEL" not in json.dumps(state)


def test_cancel_stops_a_stream_mid_flight() -> None:
    class Endless(FakeProvider):
        async def stream_chat(self, request: ChatRequest):
            while True:
                await asyncio.sleep(0.01)
                yield ChatStreamEvent(delta=".")

    with make_app(Endless("endless", ("fake-1",))) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY).json()
        time.sleep(0.05)
        client.post(created["cancel_url"])
        state = wait_for_terminal(client, created["run_id"])

    assert state["state"] == "cancelled"


# ------------------------------------------------------------------ S-6 adapter: OpenAI SSE


def sse_provider(lines: list[str], status: int = 200) -> OpenAICompatibleProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        return httpx.Response(status, text="".join(f"{line}\n" for line in lines))

    return OpenAICompatibleProvider(
        "local", "http://127.0.0.1:9999/v1", models=("m1",), transport=httpx.MockTransport(handler)
    )


def adapter_request() -> ChatRequest:
    return ChatRequest(model="m1", messages=[Message(role="user", content="hi")])


def collect(provider: OpenAICompatibleProvider) -> list[ChatStreamEvent]:
    async def run() -> list[ChatStreamEvent]:
        return [event async for event in provider.stream_chat(adapter_request())]

    return asyncio.run(run())


def test_adapter_parses_openai_sse_chunks() -> None:
    provider = sse_provider(
        [
            ": keepalive",
            'data: {"model":"m1","choices":[{"delta":{"role":"assistant"}}]}',
            'data: {"choices":[{"delta":{"content":"Hel"}}]}',
            "",
            'data: {"choices":[{"delta":{"content":"lo"}}]}',
            "data: [DONE]",
            'data: {"choices":[{"delta":{"content":"ignored"}}]}',
        ]
    )
    events = collect(provider)
    assert "".join(event.delta for event in events) == "Hello"
    assert events[-1].delta == ""
    assert events[-1].model == "m1"


def test_adapter_reports_usage_from_the_final_chunk() -> None:
    provider = sse_provider(
        [
            'data: {"choices":[{"delta":{"content":"ok"}}]}',
            'data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":1}}',
            "data: [DONE]",
        ]
    )
    events = collect(provider)
    assert events[-1].usage == {"prompt_tokens": 3, "completion_tokens": 1}


def test_adapter_stream_requests_stream_mode_and_usage() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(
            200, text='data: {"choices":[{"delta":{"content":"x"}}]}\ndata: [DONE]\n'
        )

    provider = OpenAICompatibleProvider(
        "local", "http://127.0.0.1:9999/v1", models=("m1",), transport=httpx.MockTransport(handler)
    )
    collect(provider)
    assert seen["stream"] is True
    assert seen["stream_options"] == {"include_usage": True}
    assert seen["messages"] == [{"role": "user", "content": "hi"}]


def test_adapter_rejects_a_malformed_chunk() -> None:
    provider = sse_provider(['data: {"choices": [', "data: [DONE]"])
    with pytest.raises(ProviderError, match="malformed"):
        collect(provider)


@pytest.mark.parametrize(("status", "retryable"), [(500, True), (429, True), (400, False)])
def test_adapter_stream_http_error_is_safe_and_typed(status: int, retryable: bool) -> None:
    provider = sse_provider(["sk-live-SENTINEL echoed back"], status=status)
    with pytest.raises(ProviderError) as caught:
        collect(provider)
    assert caught.value.upstream_status == status
    assert caught.value.retryable is retryable
    assert "sk-live-SENTINEL" not in str(caught.value)
    assert str(status) in str(caught.value)


def test_adapter_stream_transport_error_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    provider = OpenAICompatibleProvider(
        "local", "http://127.0.0.1:9999/v1", models=("m1",), transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ProviderError) as caught:
        collect(provider)
    assert caught.value.code == "provider_unavailable"
    assert caught.value.retryable is True


# ------------------------------------------------------------------ S-7 persistence / S-8 replay


def db_app(db_file: Path, provider: FakeProvider) -> TestClient:
    return TestClient(
        create_app(
            settings=Settings(requests_per_minute=10_000),
            providers=[provider],
            database_file=str(db_file),
        )
    )


def test_streamed_text_survives_a_restart(db_file: Path) -> None:
    provider = FakeProvider("fake", ("fake-1",), reply="persist me")
    with db_app(db_file, provider) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        run_id = created.json()["run_id"]
        wait_for_terminal(client, run_id)

    with db_app(db_file, provider) as client:
        state = client.get(f"/api/v1/runs/{run_id}").json()

    assert state["result"]["content"] == "persist me "
    assert deltas(state) == ["persist ", "me "]


def test_idempotent_replay_returns_the_streamed_run() -> None:
    provider = FakeProvider("fake", ("fake-1",), reply="replay me")
    with make_app(provider) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        run_id = created.json()["run_id"]
        wait_for_terminal(client, run_id)
        replayed = client.post("/api/v1/runs", json=run_body(), headers=KEY)

    assert replayed.status_code == 202
    assert replayed.json()["run_id"] == run_id
    assert replayed.headers["idempotent-replay"] == "true"
    assert len(provider.calls) == 1


def test_same_key_with_a_different_stream_flag_is_a_conflict() -> None:
    with make_app(FakeProvider("fake", ("fake-1",))) as client:
        first = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        wait_for_terminal(client, first.json()["run_id"])
        second = client.post("/api/v1/runs", json=run_body(stream=False), headers=KEY)

    assert second.status_code == 409
