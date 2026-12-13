from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient
from jarvis.api import create_app
from jarvis.config import Settings
from jarvis.security import (
    LocalRequestLimiter,
    LocalSecurityMiddleware,
    WebSocketTicketStore,
    validate_local_request,
)
from starlette.websockets import WebSocketDisconnect

from .conftest import FakeProvider

TOKEN = "t" * 32
AUTH = {"authorization": f"Bearer {TOKEN}"}


def test_loopback_host_is_allowed_without_origin() -> None:
    assert validate_local_request("127.0.0.1", "localhost:8000", None, "http") is None
    assert validate_local_request("::1", "[::1]:8000", None, "http") is None


@pytest.mark.parametrize(
    ("peer", "host", "origin"),
    [
        ("192.0.2.20", "localhost:8000", None),
        ("127.0.0.1", "attacker.example", None),
        ("127.0.0.1", "localhost:8000", "http://attacker.example:8000"),
        ("127.0.0.1", "localhost:8000", "http://localhost:3000"),
        ("127.0.0.1", "localhost:8000", "null"),
    ],
)
def test_nonlocal_peer_host_or_origin_is_rejected(peer: str, host: str, origin: str | None) -> None:
    assert validate_local_request(peer, host, origin, "http") is not None


def test_limiter_enforces_rate_and_concurrency_with_bounded_state() -> None:
    now = [0.0]
    limiter = LocalRequestLimiter(
        requests_per_minute=1,
        max_concurrent_requests=1,
        clock=lambda: now[0],
        max_tracked_peers=2,
    )

    assert limiter.acquire("127.0.0.1") is None
    assert limiter.acquire("127.0.0.1") == "concurrency"
    limiter.release("127.0.0.1")
    assert limiter.acquire("127.0.0.1") == "rate"
    now[0] = 60.0
    assert limiter.acquire("127.0.0.1") is None
    assert limiter.acquire("::1") is None  # limits and concurrent counts are per peer
    assert limiter.acquire("::1") == "concurrency"
    limiter.release("127.0.0.1")
    limiter.release("::1")
    now[0] = 120.0
    assert limiter.acquire("::1") is None


def test_http_rejects_untrusted_host_and_origin() -> None:
    app = create_app(settings=Settings(client_token=TOKEN), providers=[FakeProvider()])
    with TestClient(app) as client:
        bad_host = client.get("/api/v1/providers", headers={**AUTH, "host": "attacker.example"})
        bad_origin = client.get(
            "/api/v1/providers",
            headers={**AUTH, "origin": "http://attacker.example"},
        )

    assert bad_host.status_code == 403
    assert bad_host.json()["error"]["code"] == "permission_denied"
    assert bad_origin.status_code == 403
    assert bad_origin.json()["error"]["code"] == "permission_denied"


def test_duplicate_host_header_is_rejected_at_asgi_boundary() -> None:
    app_called = False

    async def app(scope, receive, send) -> None:
        nonlocal app_called
        app_called = True

    sent = []

    async def send(message) -> None:
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    middleware = LocalSecurityMiddleware(app, limiter=LocalRequestLimiter())
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/api/v1/providers",
        "raw_path": b"/api/v1/providers",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"localhost"), (b"host", b"localhost")],
        "client": ("127.0.0.1", 1234),
        "server": ("127.0.0.1", 8000),
    }
    asyncio.run(middleware(scope, receive, send))

    assert not app_called
    assert sent[0]["status"] == 403
    assert b"invalid or ambiguous Host/Origin headers" in sent[1]["body"]


def test_websocket_tickets_are_peer_bound_one_use_and_expire() -> None:
    now = [0.0]
    store = WebSocketTicketStore(ttl_seconds=30, clock=lambda: now[0])

    peer_bound = store.issue("127.0.0.1")
    assert not store.consume(peer_bound, "127.0.0.2")
    assert not store.consume(peer_bound, "127.0.0.1")

    expired = store.issue("127.0.0.1")
    now[0] = 30.0
    assert not store.consume(expired, "127.0.0.1")

    one_use = store.issue("127.0.0.1")
    assert store.consume(one_use, "127.0.0.1")
    assert not store.consume(one_use, "127.0.0.1")


def test_http_rate_limit_returns_retryable_429() -> None:
    app = create_app(
        settings=Settings(client_token=TOKEN, requests_per_minute=1),
        providers=[FakeProvider()],
    )
    with TestClient(app) as client:
        first = client.get("/health")
        second = client.get("/health")

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["detail"] == "request rate limit exceeded"


def test_websocket_rejects_cross_origin_even_with_token() -> None:
    app = create_app(settings=Settings(client_token=TOKEN), providers=[FakeProvider()])
    with (
        TestClient(app) as client,
        pytest.raises(WebSocketDisconnect) as caught,
        client.websocket_connect(
            "/ws/events",
            headers={**AUTH, "origin": "http://attacker.example"},
        ),
    ):
        pass

    assert caught.value.code == 4403


def test_browser_websocket_uses_short_lived_one_use_ticket() -> None:
    app = create_app(settings=Settings(client_token=TOKEN), providers=[FakeProvider()])
    with TestClient(app) as client:
        ticket_response = client.post("/api/v1/ws-ticket", headers=AUTH)
        assert ticket_response.status_code == 200
        assert ticket_response.headers["cache-control"] == "no-store"
        ticket = ticket_response.json()
        assert ticket["expires_in"] == 30
        protocols = [ticket["events_subprotocol"], ticket["ticket_subprotocol"]]

        with client.websocket_connect("/ws/events", subprotocols=protocols) as websocket:
            assert websocket.accepted_subprotocol == "jarvis.events.v1"

        with (
            pytest.raises(WebSocketDisconnect) as caught,
            client.websocket_connect("/ws/events", subprotocols=protocols),
        ):
            pass

    assert caught.value.code == 4401


def test_websocket_ticket_endpoint_requires_bearer_token() -> None:
    app = create_app(settings=Settings(client_token=TOKEN), providers=[FakeProvider()])
    with TestClient(app) as client:
        response = client.post("/api/v1/ws-ticket")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
