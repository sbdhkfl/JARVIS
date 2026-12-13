from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from jarvis.api import create_app
from jarvis.config import Settings
from jarvis.errors import provider_failure_message
from jarvis.providers.base import ProviderError

from .conftest import FakeProvider

KEY = {"idempotency-key": "test-key-0001"}


def run_body(content: str = "hello", **overrides) -> dict:
    body = {
        "operation": "chat",
        "provider_id": None,
        "model_id": "fake-1",
        "messages": [{"role": "user", "content": [{"type": "text", "text": content}]}],
        "options": {"temperature": 0.2, "max_output_tokens": 32},
        "required_capabilities": [],
        "tool_policy": "disabled",
    }
    body.update(overrides)
    return body


def wait_for_terminal(client: TestClient, run_id: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    state: dict = {}
    while time.monotonic() < deadline:
        state = client.get(f"/api/v1/runs/{run_id}").json()
        if state["state"] in {"succeeded", "failed", "cancelled", "timed_out"}:
            return state
        time.sleep(0.02)
    raise AssertionError(f"run did not finish in time: {state}")


def test_idempotency_key_is_required(app) -> None:
    with TestClient(app) as client:
        response = client.post("/api/v1/runs", json=run_body())

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"
    assert "Idempotency-Key" in response.json()["error"]["message"]


@pytest.mark.parametrize("key", ["short", "has space in it", "x" * 129])
def test_malformed_idempotency_key_rejected(app, key: str) -> None:
    with TestClient(app) as client:
        response = client.post("/api/v1/runs", json=run_body(), headers={"idempotency-key": key})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"


def test_run_completes_and_reports_result(app, fake_provider) -> None:
    with TestClient(app) as client:
        response = client.post("/api/v1/runs", json=run_body("status report"), headers=KEY)
        assert response.status_code == 202
        created = response.json()
        assert created["state"] in {"queued", "running", "succeeded"}
        assert created["events_url"] == f"/api/v1/runs/{created['run_id']}/events"
        assert created["cancel_url"] == f"/api/v1/runs/{created['run_id']}/cancel"
        final = wait_for_terminal(client, created["run_id"])

    assert final["state"] == "succeeded"
    assert final["result"]["content"] == "echo: status report"
    assert final["provider_id"] == "fake"
    assert final["model_id"] == "fake-1"
    assert final["ended_at"]
    assert fake_provider.calls[0].temperature == 0.2
    assert fake_provider.calls[0].max_tokens == 32


def test_idempotent_replay_returns_same_run_and_one_call(app, fake_provider) -> None:
    with TestClient(app) as client:
        first = client.post("/api/v1/runs", json=run_body(), headers=KEY)
        second = client.post("/api/v1/runs", json=run_body(), headers=KEY)

    assert first.status_code == second.status_code == 202
    assert first.json()["run_id"] == second.json()["run_id"]
    assert second.headers["idempotent-replay"] == "true"
    assert "idempotent-replay" not in first.headers
    assert len(fake_provider.calls) == 1


def test_same_key_with_different_body_is_rejected(app, fake_provider) -> None:
    with TestClient(app) as client:
        client.post("/api/v1/runs", json=run_body("one"), headers=KEY)
        response = client.post("/api/v1/runs", json=run_body("two"), headers=KEY)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_request"
    assert len(fake_provider.calls) == 1


def test_unknown_run_is_404_envelope(app) -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/runs/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_sse_stream_carries_started_and_completed(app) -> None:
    with TestClient(app) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY).json()
        wait_for_terminal(client, created["run_id"])
        response = client.get(f"/api/v1/runs/{created['run_id']}/events")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    text = response.text
    assert "event: run.started" in text
    assert "event: run.completed" in text
    assert created["run_id"] in text
    assert '"schema_version": 1' in text


def test_unsupported_capability_is_rejected_before_creating_a_run() -> None:
    # The default fake implements streaming, so denial has to come from an explicit override.
    provider = FakeProvider(
        "plain", ("fake-1",), capability_overrides={"fake-1": {"streaming": False}}
    )
    app = create_app(settings=Settings(), providers=[provider])
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/runs", json=run_body(required_capabilities=["streaming"]), headers=KEY
        )

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "capability_unsupported"
    assert "streaming" in error["message"]
    assert provider.calls == []


def test_unknown_capability_name_is_rejected(app) -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/runs", json=run_body(required_capabilities=["telepathy"]), headers=KEY
        )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "capability_unknown"


def test_capability_override_allows_the_run() -> None:
    # A user override also *grants* a capability the adapter does not implement itself.
    provider = FakeProvider(
        "capped", ("cap-1",), capability_overrides={"cap-1": {"vision": True}}
    )
    app = create_app(settings=Settings(), providers=[provider])
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/runs",
            json=run_body("hi", model_id="cap-1", required_capabilities=["vision"]),
            headers=KEY,
        )
        assert response.status_code == 202

    assert response.json()["provider_id"] == "capped"


def test_session_id_is_rejected_until_ownership_is_implemented(app) -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/runs",
            json=run_body(session_id="unowned-session"),
            headers=KEY,
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert "session ownership" in response.json()["error"]["message"]


def test_provider_id_without_model_id_is_rejected(app) -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/runs", json=run_body(provider_id="fake", model_id=None), headers=KEY
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_unknown_provider_is_rejected(app) -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/runs", json=run_body(provider_id="ghost", model_id="m"), headers=KEY
        )

    assert response.status_code == 400
    assert "unknown provider" in response.json()["error"]["message"]


def test_tool_policy_cannot_be_enabled_by_the_caller(app) -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/runs", json=run_body(tool_policy="enabled"), headers=KEY
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_provider_failure_fails_the_run_without_free_text() -> None:
    provider = FakeProvider(error="leak sk-live-SENTINEL from https://user:pw@internal")
    app = create_app(settings=Settings(), providers=[provider])
    with TestClient(app) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY).json()
        final = wait_for_terminal(client, created["run_id"])

    assert final["state"] == "failed"
    assert final["error"] == {
        "code": "provider_unavailable",
        "message": "provider request failed",
        "retryable": False,
    }
    assert "SENTINEL" not in str(final)


def test_cancel_is_idempotent_and_marks_the_run_cancelled() -> None:
    provider = FakeProvider(delay=5.0)
    app = create_app(settings=Settings(), providers=[provider])
    with TestClient(app) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY).json()
        first = client.post(created["cancel_url"])
        second = client.post(created["cancel_url"])

    assert first.status_code == second.status_code == 202
    assert first.json()["state"] == "cancelled"
    assert second.json()["state"] == "cancelled"


def test_runs_require_the_client_token() -> None:
    token = "t" * 32
    app = create_app(
        settings=Settings(client_token=token),
        providers=[FakeProvider()],
    )
    with TestClient(app) as client:
        response = client.post("/api/v1/runs", json=run_body(), headers=KEY)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_provider_failure_message_discards_an_unknown_code() -> None:
    message = provider_failure_message(
        "p", ProviderError("raw text", code="<script>alert(1)</script>", upstream_status=500)
    )
    assert message == "p: provider request failed (provider_unavailable), upstream status 500"

def test_cancel_emits_run_cancelled_event() -> None:
    provider = FakeProvider(delay=5.0)
    app = create_app(settings=Settings(), providers=[provider])
    with TestClient(app) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY).json()
        client.post(created["cancel_url"])
        stream = client.get(created["events_url"])

    assert "event: run.cancelled" in stream.text

def test_unexpected_exception_fails_the_run_instead_of_hanging() -> None:
    provider = FakeProvider(raises=RuntimeError("raw text sk-live-SENTINEL"))
    app = create_app(settings=Settings(), providers=[provider])
    with TestClient(app) as client:
        created = client.post("/api/v1/runs", json=run_body(), headers=KEY).json()
        final = wait_for_terminal(client, created["run_id"])

    assert final["state"] == "failed"
    assert final["error"] == {
        "code": "provider_unavailable",
        "message": "provider request failed",
        "retryable": False,
    }
    assert "SENTINEL" not in str(final)
