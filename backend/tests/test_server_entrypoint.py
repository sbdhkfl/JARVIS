"""T-117 R-1: the server refuses to bind anything but a loopback address."""

from __future__ import annotations

import pytest
from jarvis.__main__ import local_host, main, parse_args


def test_loopback_hosts_are_accepted() -> None:
    for host in ("127.0.0.1", "::1", "[::1]", "localhost"):
        assert local_host(host) == host


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.10", "10.0.0.1", "example.com"])
def test_non_loopback_hosts_are_refused_before_binding(host: str) -> None:
    with pytest.raises(SystemExit) as caught:
        local_host(host)
    message = str(caught.value)
    assert "local-only" in message
    assert "127.0.0.1" in message


def test_defaults_bind_to_loopback() -> None:
    args = parse_args([])
    assert args.host == "127.0.0.1"
    assert args.port == 8000
    assert args.reload is False


def test_refusal_happens_before_uvicorn_starts(monkeypatch) -> None:
    started: list[tuple] = []
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: started.append((args, kwargs)))
    with pytest.raises(SystemExit):
        main(["--host", "0.0.0.0", "--port", "9000"])
    assert started == []  # nothing was bound


def test_main_passes_the_loopback_host_to_uvicorn(monkeypatch) -> None:
    started: list[tuple] = []
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: started.append((args, kwargs)))
    assert main(["--host", "127.0.0.1", "--port", "9123"]) == 0
    args, kwargs = started[0]
    assert args == ("jarvis.api:app",)
    assert kwargs["host"] == "127.0.0.1"
    assert kwargs["port"] == 9123
