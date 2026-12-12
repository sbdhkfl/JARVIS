from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from jarvis.api import create_app
from jarvis.config import Settings
from starlette.websockets import WebSocketDisconnect

from .conftest import FakeProvider

TOKEN = "t" * 32
AUTH = {"authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def secured_app():
    return create_app(
        settings=Settings(client_token=TOKEN),
        providers=[FakeProvider("fake", ("fake-1",))],
    )


def chat_body() -> dict:
    return {"messages": [{"role": "user", "content": "hi"}], "model": "fake-1"}


def test_v1_providers_requires_token(secured_app) -> None:
    with TestClient(secured_app) as client:
        response = client.get("/api/v1/providers")

    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == "unauthorized"
    assert error["correlation_id"] == response.headers["x-correlation-id"]


def test_wrong_token_rejected(secured_app) -> None:
    with TestClient(secured_app) as client:
        response = client.get("/api/v1/providers", headers={"authorization": "Bearer " + "x" * 32})

    assert response.status_code == 401


def test_correct_token_accepted(secured_app) -> None:
    with TestClient(secured_app) as client:
        assert client.get("/api/v1/providers", headers=AUTH).status_code == 200
        assert client.post("/chat", json=chat_body(), headers=AUTH).status_code == 200


def test_health_stays_open(secured_app) -> None:
    with TestClient(secured_app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/v1/health").status_code == 200


def test_legacy_route_keeps_detail_shape_on_401(secured_app) -> None:
    with TestClient(secured_app) as client:
        response = client.get("/providers")

    assert response.status_code == 401
    assert "detail" in response.json()
    assert "error" not in response.json()


def test_token_never_appears_in_responses(secured_app) -> None:
    with TestClient(secured_app) as client:
        body = client.get("/api/v1/health").text + client.get("/api/v1/providers", headers=AUTH).text

    assert TOKEN not in body
    assert "t" * 32 not in body.replace(TOKEN, "")


def test_websocket_requires_token(secured_app) -> None:
    with TestClient(secured_app) as client, pytest.raises(WebSocketDisconnect) as caught:
        _connect_without_token(client)

    assert caught.value.code == 4401


def _connect_without_token(client: TestClient) -> None:
    with client.websocket_connect("/ws/events"):
        pass


def test_websocket_accepts_valid_token(secured_app) -> None:
    with (
        TestClient(secured_app) as client,
        client.websocket_connect("/ws/events", headers=AUTH) as ws,
    ):
        assert client.post("/chat", json=chat_body(), headers=AUTH).status_code == 200
        assert ws.receive_json()["type"] == "chat.completed"
