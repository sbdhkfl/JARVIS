"""T-117 R-1: the server refuses to bind anything but a loopback address."""

from __future__ import annotations

import sys

import pytest
from jarvis.__main__ import _browser_url, local_host, main, parse_args
from jarvis.config import Settings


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
    assert args.no_browser is False
    assert args.open_browser is False
    assert args.app is False


def test_browser_url_formats_ipv4_and_ipv6_loopback() -> None:
    assert _browser_url("127.0.0.1", 8000) == "http://127.0.0.1:8000/"
    assert _browser_url("localhost", 9000) == "http://localhost:9000/"
    assert _browser_url("::1", 8000) == "http://[::1]:8000/"
    assert _browser_url("[::1]", 8000) == "http://[::1]:8000/"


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


def test_packaged_executable_rejects_reload_before_loading(monkeypatch) -> None:
    started: list[tuple] = []
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: started.append((args, kwargs)))
    monkeypatch.setattr(
        "jarvis.__main__.load_settings",
        lambda: pytest.fail("reload should be rejected before configuration"),
    )
    assert main(["--reload"]) == 2
    assert started == []


def test_frozen_executable_generates_ephemeral_client_token(monkeypatch) -> None:
    import jarvis.__main__ as entrypoint

    env: dict[str, str] = {}
    captured: dict = {}
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(entrypoint.os, "environ", env)
    monkeypatch.setattr(
        entrypoint,
        "load_settings",
        lambda: Settings(client_token=env["JARVIS_CLIENT_TOKEN"], dev_mode=False),
    )
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: captured.update(uvicorn=kwargs))
    monkeypatch.setattr(
        entrypoint,
        "_schedule_browser",
        lambda url, *, token=None, app_window=False: captured.update(
            browser=(url, token), app_window=app_window
        ),
    )

    assert main(["--port", "9123"]) == 0
    assert captured["uvicorn"]["port"] == 9123
    url, token = captured["browser"]
    assert url == "http://127.0.0.1:9123/"
    assert token == env["JARVIS_CLIENT_TOKEN"]
    assert token is not None and len(token) >= 32
    assert captured["app_window"] is False


def test_app_mode_generates_a_token_and_requests_an_app_window(monkeypatch) -> None:
    import jarvis.__main__ as entrypoint

    env: dict[str, str] = {}
    captured: dict = {}
    monkeypatch.setattr(entrypoint.os, "environ", env)
    monkeypatch.setattr(
        entrypoint,
        "load_settings",
        lambda: Settings(client_token=env["JARVIS_CLIENT_TOKEN"], dev_mode=False),
    )
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: captured.update(uvicorn=kwargs))
    monkeypatch.setattr(
        entrypoint,
        "_schedule_browser",
        lambda url, *, token=None, app_window=False: captured.update(
            browser=(url, token), app_window=app_window
        ),
    )

    assert main(["--app", "--port", "9124"]) == 0
    url, token = captured["browser"]
    assert url == "http://127.0.0.1:9124/"
    assert token == env["JARVIS_CLIENT_TOKEN"]
    assert token is not None and len(token) >= 32
    assert captured["app_window"] is True


def test_app_mode_respects_explicit_token_and_dev_mode(monkeypatch) -> None:
    import jarvis.__main__ as entrypoint

    captured: dict = {}
    env = {"JARVIS_DEV": "1"}
    monkeypatch.setattr(entrypoint.os, "environ", env)
    monkeypatch.setattr(entrypoint, "load_settings", lambda: Settings(dev_mode=True))
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        entrypoint,
        "_schedule_browser",
        lambda url, *, token=None, app_window=False: captured.update(
            browser=(url, token), app_window=app_window
        ),
    )
    assert main(["--app", "--port", "9125"]) == 0
    assert captured["browser"] == ("http://127.0.0.1:9125/", None)
    assert captured["app_window"] is True
    assert "JARVIS_CLIENT_TOKEN" not in env

    configured = "configured-token-" + "x" * 24
    env = {"JARVIS_CLIENT_TOKEN": configured}
    captured.clear()
    monkeypatch.setattr(entrypoint.os, "environ", env)
    monkeypatch.setattr(entrypoint, "load_settings", lambda: Settings(client_token=configured))
    assert main(["--app", "--port", "9126"]) == 0
    assert captured["browser"] == ("http://127.0.0.1:9126/", None)
    assert env["JARVIS_CLIENT_TOKEN"] == configured


def test_open_browser_stays_a_regular_browser_tab(monkeypatch) -> None:
    import jarvis.__main__ as entrypoint

    captured: dict = {}
    monkeypatch.setattr(entrypoint.os, "environ", {})
    monkeypatch.setattr(entrypoint, "load_settings", lambda: Settings(dev_mode=True))
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        entrypoint,
        "_schedule_browser",
        lambda url, *, token=None, app_window=False: captured.update(
            browser=(url, token), app_window=app_window
        ),
    )
    assert main(["--open-browser", "--port", "9127"]) == 0
    assert captured["browser"] == ("http://127.0.0.1:9127/", None)
    assert captured["app_window"] is False


def test_app_mode_with_no_browser_does_not_open_a_window(monkeypatch) -> None:
    import jarvis.__main__ as entrypoint

    called: list = []
    monkeypatch.setattr(entrypoint.os, "environ", {})
    monkeypatch.setattr(entrypoint, "load_settings", lambda: Settings(dev_mode=True))
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        entrypoint, "_schedule_browser", lambda *args, **kwargs: called.append(True)
    )
    assert main(["--app", "--no-browser", "--port", "9128"]) == 0
    assert called == []


def test_no_browser_suppresses_dashboard_launch(monkeypatch) -> None:
    called: list = []
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "jarvis.__main__._schedule_browser", lambda *args, **kwargs: called.append(True)
    )
    assert main(["--open-browser", "--no-browser"]) == 0
    assert called == []
