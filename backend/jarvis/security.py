"""Local-only request controls for the HTTP and WebSocket API.

Remote pairing is deliberately not implemented: until that trust flow exists, requests from
non-loopback peers are refused even if the application socket was bound to a public interface.
"""

from __future__ import annotations

import ipaddress
import re
import secrets
from collections import OrderedDict
from collections.abc import Callable
from threading import Lock
from time import monotonic
from typing import Any
from urllib.parse import urlsplit

from starlette.responses import JSONResponse

TEST_CLIENT_HOSTS = frozenset({"testclient"})
TEST_SERVER_HOSTS = frozenset({"testserver"})
WS_EVENTS_PROTOCOL = "jarvis.events.v1"
WS_TICKET_PREFIX = "jarvis.ticket."


def _authority(value: str) -> tuple[str, int | None] | None:
    """Parse a Host-like authority without accepting userinfo or URL components."""
    if not value or value != value.strip() or any(char in value for char in ",\\\r\n"):
        return None
    try:
        parsed = urlsplit(f"//{value}")
        if (
            parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.hostname is None
        ):
            return None
        port = parsed.port
    except ValueError:
        return None
    return parsed.hostname.rstrip(".").lower(), port


def _is_local_hostname(hostname: str) -> bool:
    if hostname == "localhost" or hostname in TEST_SERVER_HOSTS:
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def is_loopback_peer(peer: str | None) -> bool:
    if peer in TEST_CLIENT_HOSTS:
        return True
    if not peer:
        return False
    if peer.lower().rstrip(".") == "localhost":
        return True  # a name for the loopback interface, as Uvicorn binds it
    try:
        return ipaddress.ip_address(peer.strip("[]")).is_loopback
    except ValueError:
        return False


def validate_local_request(
    peer: str | None,
    host_header: str | None,
    origin_header: str | None,
    scheme: str,
) -> str | None:
    """Return a safe rejection message, or None when this is an allowed local request."""
    if not is_loopback_peer(peer):
        return "only loopback clients are allowed; remote pairing is not enabled"

    host = _authority(host_header or "")
    if host is None or not _is_local_hostname(host[0]):
        return "invalid or non-local Host header"

    if origin_header is None:
        return None  # Non-browser clients need not send Origin.
    try:
        origin = urlsplit(origin_header)
        origin_port = origin.port
    except ValueError:
        return "invalid Origin header"
    if (
        origin.scheme not in {"http", "https"}
        or origin.username is not None
        or origin.password is not None
        or origin.hostname is None
        or origin.path not in {"", "/"}
        or origin.query
        or origin.fragment
    ):
        return "invalid Origin header"

    origin_host = origin.hostname.rstrip(".").lower()
    expected_scheme = "https" if scheme in {"https", "wss"} else "http"
    effective_origin_port = origin_port or (443 if origin.scheme == "https" else 80)
    effective_host_port = host[1] or (443 if expected_scheme == "https" else 80)
    if (
        origin.scheme != expected_scheme
        or not _is_local_hostname(origin_host)
        or origin_host != host[0]
        or effective_origin_port != effective_host_port
    ):
        return "Origin must match the local request origin"
    return None


class LocalRequestLimiter:
    """Bounded per-peer token-bucket rate limit and in-flight request cap."""

    def __init__(
        self,
        requests_per_minute: int = 120,
        max_concurrent_requests: int = 20,
        *,
        clock: Callable[[], float] = monotonic,
        max_tracked_peers: int = 16,
    ) -> None:
        self._capacity = float(requests_per_minute)
        self._refill_per_second = self._capacity / 60.0
        self._max_concurrent = max_concurrent_requests
        self._clock = clock
        self._max_tracked_peers = max_tracked_peers
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()
        self._active: dict[str, int] = {}
        self._lock = Lock()

    def acquire(self, peer: str) -> str | None:
        """Acquire one request slot; return `rate`/`concurrency` when rejecting."""
        now = self._clock()
        with self._lock:
            active = self._active.get(peer, 0)
            if active >= self._max_concurrent or (
                active == 0 and len(self._active) >= self._max_tracked_peers
            ):
                return "concurrency"

            previous = self._buckets.get(peer)
            if previous is None:
                tokens, updated = self._capacity, now
            else:
                old_tokens, old_updated = previous
                tokens = min(
                    self._capacity,
                    old_tokens + max(0.0, now - old_updated) * self._refill_per_second,
                )
                updated = now
            if tokens < 1.0:
                self._buckets[peer] = (tokens, updated)
                self._buckets.move_to_end(peer)
                return "rate"

            self._buckets[peer] = (tokens - 1.0, updated)
            self._buckets.move_to_end(peer)
            while len(self._buckets) > self._max_tracked_peers:
                self._buckets.popitem(last=False)
            self._active[peer] = active + 1
            return None

    def release(self, peer: str) -> None:
        with self._lock:
            active = self._active.get(peer, 0)
            if active <= 1:
                self._active.pop(peer, None)
            else:
                self._active[peer] = active - 1


class LocalSecurityMiddleware:
    """Reject non-local requests and bound accepted HTTP/WS work per peer."""

    def __init__(self, app: Any, *, limiter: LocalRequestLimiter) -> None:
        self.app = app
        self.limiter = limiter

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        scope_type = scope.get("type")
        if scope_type not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return

        headers: dict[str, list[str]] = {}
        for key, value in scope.get("headers", []):
            name = key.decode("latin-1").lower()
            headers.setdefault(name, []).append(value.decode("latin-1"))
        client = scope.get("client")
        peer = client[0] if client else None
        host_values = headers.get("host", [])
        origin_values = headers.get("origin", [])
        reason: str | None
        if len(host_values) != 1 or len(origin_values) > 1:
            reason = "invalid or ambiguous Host/Origin headers"
        else:
            reason = validate_local_request(
                peer,
                host_values[0],
                origin_values[0] if origin_values else None,
                scope.get("scheme", "http"),
            )
        if reason is not None:
            await self._reject(scope, receive, send, 4403, 403, "permission_denied", reason)
            return

        peer_key = str(peer)
        limited = self.limiter.acquire(peer_key)
        if limited is not None:
            message = (
                "too many concurrent requests"
                if limited == "concurrency"
                else "request rate limit exceeded"
            )
            await self._reject(scope, receive, send, 4429, 429, "rate_limited", message)
            return

        try:
            await self.app(scope, receive, send)
        finally:
            self.limiter.release(peer_key)

    async def _reject(
        self,
        scope: dict[str, Any],
        receive: Any,
        send: Any,
        websocket_code: int,
        status_code: int,
        error_code: str,
        message: str,
    ) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": websocket_code, "reason": message})
            return

        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        incoming_id = headers.get("x-correlation-id", "")
        correlation = (
            incoming_id
            if re.fullmatch(r"[A-Za-z0-9._-]{1,128}", incoming_id)
            else secrets.token_hex(16)
        )
        if scope.get("path", "").startswith("/api/v1"):
            content: dict[str, Any] = {
                "error": {
                    "code": error_code,
                    "message": message,
                    "retryable": status_code == 429,
                    "correlation_id": correlation,
                }
            }
        else:
            content = {"detail": message}
        response = JSONResponse(
            status_code=status_code,
            content=content,
            headers={"x-correlation-id": correlation},
        )
        await response(scope, receive, send)


class WebSocketTicketStore:
    """Short-lived, one-use tickets for browser WebSocket handshakes."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 30.0,
        capacity: int = 1024,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._ttl = ttl_seconds
        self._capacity = capacity
        self._clock = clock
        self._tickets: OrderedDict[str, tuple[str, float]] = OrderedDict()
        self._lock = Lock()

    def _prune(self, now: float) -> None:
        expired = [ticket for ticket, (_, expiry) in self._tickets.items() if expiry <= now]
        for ticket in expired:
            self._tickets.pop(ticket, None)

    def issue(self, peer: str) -> str:
        now = self._clock()
        ticket = secrets.token_urlsafe(32)
        with self._lock:
            self._prune(now)
            while len(self._tickets) >= self._capacity:
                self._tickets.popitem(last=False)
            self._tickets[ticket] = (peer, now + self._ttl)
        return ticket

    def consume(self, ticket: str, peer: str) -> bool:
        now = self._clock()
        with self._lock:
            self._prune(now)
            issued = self._tickets.pop(ticket, None)
        return issued is not None and issued[0] == peer


__all__ = [
    "TEST_CLIENT_HOSTS",
    "TEST_SERVER_HOSTS",
    "WS_EVENTS_PROTOCOL",
    "WS_TICKET_PREFIX",
    "LocalRequestLimiter",
    "LocalSecurityMiddleware",
    "WebSocketTicketStore",
    "is_loopback_peer",
    "validate_local_request",
]
