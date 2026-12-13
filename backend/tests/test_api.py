from __future__ import annotations

from fastapi.testclient import TestClient
from jarvis.api import create_app
from jarvis.config import Settings

from .conftest import FakeProvider


def chat_body(model: str | None = "fake-1") -> dict:
    return {"messages": [{"role": "user", "content": "hello"}], "model": model}


def test_health_reports_providers(app) -> None:
    with TestClient(app) as client:
        body = client.get("/health").json()

    assert body["status"] == "ok"
    assert body["providers"] == ["fake"]
    assert body["event_subscribers"] == 0


def test_providers_endpoint_lists_models(app) -> None:
    with TestClient(app) as client:
        assert client.get("/providers").json() == [{"name": "fake", "models": ["fake-1"]}]


def test_chat_round_trip(app, fake_provider) -> None:
    with TestClient(app) as client:
        response = client.post("/chat", json=chat_body())

    assert response.status_code == 200
    assert response.json() == {
        "content": "echo: hello",
        "model": "fake-1",
        "provider": "fake",
        "usage": {"total_tokens": 3},
    }
    assert fake_provider.calls[0].messages[0].content == "hello"


def test_chat_with_explicit_provider_prefix(app, fake_provider) -> None:
    with TestClient(app) as client:
        response = client.post("/chat", json=chat_body(model="fake/other-model"))

    assert response.status_code == 200
    assert fake_provider.calls[0].model == "other-model"


def test_chat_rejects_unknown_provider(app) -> None:
    with TestClient(app) as client:
        response = client.post("/chat", json=chat_body(model="ghost/fake-1"))

    assert response.status_code == 400
    assert "unknown provider" in response.json()["detail"]


def test_chat_rejects_empty_messages(app) -> None:
    with TestClient(app) as client:
        response = client.post("/chat", json={"messages": []})

    assert response.status_code == 422


def test_chat_without_providers_returns_503() -> None:
    app = create_app(settings=Settings(), providers=[])
    with TestClient(app) as client:
        response = client.post("/chat", json=chat_body())

    assert response.status_code == 503
    assert "no model providers" in response.json()["detail"]


def test_provider_failure_surfaces_as_502() -> None:
    app = create_app(settings=Settings(), providers=[FakeProvider(error="upstream exploded")])
    with TestClient(app) as client:
        response = client.post("/chat", json=chat_body())

    assert response.status_code == 502
    assert response.json()["detail"] == "fake: provider request failed (provider_unavailable)"


def test_legacy_chat_never_echoes_adapter_free_text() -> None:
    # An adapter (or injected provider) that violates the safe-message contract must still
    # not be able to leak through the legacy route.
    app = create_app(
        settings=Settings(),
        providers=[FakeProvider(error="leak sk-live-SENTINEL at https://user:pw@internal")],
    )
    with TestClient(app) as client:
        response = client.post("/chat", json=chat_body())

    assert response.status_code == 502
    body = response.text
    assert "sk-live-SENTINEL" not in body
    assert "internal" not in body
    assert "provider request failed" in body


def test_websocket_receives_chat_event(app) -> None:
    with TestClient(app) as client, client.websocket_connect("/ws/events") as ws:
        assert client.post("/chat", json=chat_body()).status_code == 200
        event = ws.receive_json()

    assert event["type"] == "chat.completed"
    assert event["payload"]["provider"] == "fake"
    assert event["payload"]["model"] == "fake-1"

def test_provider_failure_event_carries_only_sanitized_fields() -> None:
    app = create_app(
        settings=Settings(),
        providers=[
            FakeProvider(
                error="upstream exploded sk-live-SENTINEL",
                error_code="sk-live-CODE-SENTINEL",
            )
        ],
    )
    with TestClient(app) as client, client.websocket_connect("/ws/events") as ws:
        response = client.post("/chat", json=chat_body())
        assert response.status_code == 502
        event = ws.receive_json()

    assert "sk-live-CODE-SENTINEL" not in response.text
    assert event["type"] == "chat.failed"
    assert set(event["payload"]) == {"provider", "model", "code", "retryable", "upstream_status"}
    assert event["payload"]["code"] == "provider_unavailable"
    assert "sk-live-SENTINEL" not in str(event)
    assert "sk-live-CODE-SENTINEL" not in str(event)
