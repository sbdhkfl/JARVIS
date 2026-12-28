"""JARVIS desktop server: `python -m jarvis` (T-117/R-1).

This is the only supported way to start the local server. It binds to loopback only and
refuses a non-loopback host before Uvicorn ever opens the socket: the request middleware and
the socket now enforce the same rule instead of leaving it to the operator's command line.
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

from .config import ConfigError, load_settings, writable_state_dir
from .security import is_loopback_peer


def local_host(requested: str) -> str:
    """Return `requested` when it is a loopback address, else refuse to start."""
    if not is_loopback_peer(requested):
        raise SystemExit(
            f"refusing to bind {requested!r}: JARVIS is local-only. "
            "Use 127.0.0.1 (or another loopback address) and reach it from this machine."
        )
    return requested


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="jarvis", description="Run the local JARVIS server.")
    parser.add_argument("--host", default="127.0.0.1", help="loopback address to bind")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true", help="auto-reload on code changes")
    parser.add_argument(
        "--app",
        action="store_true",
        help="open the cockpit as a native desktop app window (Edge/Chrome app mode)",
    )
    parser.add_argument(
        "--open-browser", action="store_true", help="open the dashboard in the default browser"
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="do not open the dashboard automatically"
    )
    return parser.parse_args(argv)


def _browser_url(host: str, port: int) -> str:
    if host in {"0.0.0.0", "::"}:
        host = "127.0.0.1"
    if not (host.startswith("[") and host.endswith("]")) and ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}/"


def _socket_target(host: str) -> tuple[str, int]:
    host = host.strip("[]")
    if host in {"0.0.0.0", "::", "localhost"}:
        host = "127.0.0.1"
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    return host, family


def _port_bindable(host: str, port: int) -> bool:
    target, family = _socket_target(host)
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((target, port))
        except OSError:
            return False
    return True


def _select_port(host: str, requested: int) -> int:
    if _port_bindable(host, requested):
        return requested
    target, family = _socket_target(host)
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.bind((target, 0))
        return int(sock.getsockname()[1])


def _wait_for_server(host: str, port: int, timeout: float = 20.0) -> bool:
    target, family = _socket_target(host)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.3)
            if sock.connect_ex((target, port)) == 0:
                return True
        time.sleep(0.15)
    return False


def _report_error(message: str) -> None:
    try:
        if sys.stderr is not None:
            print(message, file=sys.stderr, flush=True)
    except OSError:
        pass
    if (
        getattr(sys, "frozen", False)
        and os.environ.get("JARVIS_WINDOWED") == "1"
        and sys.platform == "win32"
    ):
        try:
            import ctypes

            user32 = getattr(getattr(ctypes, "windll", None), "user32", None)
            if user32 is not None:
                user32.MessageBoxW(0, message, "JARVIS", 0x10)
        except (OSError, AttributeError):
            pass


def _app_data_dir() -> Path:
    return writable_state_dir()


def _find_app_browser() -> str | None:
    """Prefer a Chromium app window (Edge/Chrome) so JARVIS looks like a desktop app."""
    candidates: list[Path] = []
    for env_name in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = (os.environ.get(env_name) or "").strip()
        if not base:
            continue
        candidates.extend(
            [
                Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe",
            ]
        )
    for executable in ("msedge", "chrome"):
        found = shutil.which(executable)
        if found:
            candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _launch_desktop_window(browser_url: str, fallback_url: str) -> None:
    browser = _find_app_browser()
    if browser is None:
        try:
            opened = webbrowser.open(browser_url)
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            _report_error(f"Open the JARVIS dashboard at {fallback_url}")
        return
    profile = _app_data_dir() / "browser-profile"
    try:
        profile.mkdir(parents=True, exist_ok=True)
    except OSError:
        profile = _app_data_dir()
    temp_dir = _app_data_dir() / "browser-temp"
    try:
        temp_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        temp_dir = profile
    browser_env = os.environ.copy()
    browser_env["TEMP"] = str(temp_dir)
    browser_env["TMP"] = str(temp_dir)
    command = [
        browser,
        f"--app={browser_url}",
        f"--user-data-dir={profile}",
        "--window-size=1440,940",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-mode",
        "--disable-features=msEdgeFirstRunExperience",
    ]
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if sys.platform == "win32" else 0
    try:
        process = subprocess.Popen(
            command,
            env=browser_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    except OSError:
        try:
            opened = webbrowser.open(browser_url)
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            _report_error(f"Open the JARVIS dashboard at {fallback_url}")
        return
    try:
        process.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        process.wait()
        # The app window owned this process; closing it closes JARVIS too.
        os._exit(0)


def _schedule_browser(
    url: str, *, token: str | None = None, app_window: bool = False
) -> None:
    browser_url = f"{url}#token={token}" if token else url
    parts = urlsplit(url)
    server_host = parts.hostname or "127.0.0.1"
    server_port = parts.port or 8000

    def open_dashboard() -> None:
        if not _wait_for_server(server_host, server_port):
            _report_error("JARVIS did not start in time. Check the JARVIS log and try again.")
            return
        if app_window or getattr(sys, "frozen", False):
            _launch_desktop_window(browser_url, url)
            return
        try:
            opened = webbrowser.open(browser_url)
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            _report_error(f"Open the JARVIS dashboard at {url}")

    timer = threading.Timer(0.2, open_dashboard)
    timer.daemon = True
    timer.start()


def _interactive_console() -> bool:
    try:
        return bool(sys.stderr is not None and sys.stderr.isatty())
    except (AttributeError, OSError):
        return False


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    host = local_host(args.host)
    frozen = bool(getattr(sys, "frozen", False))
    if args.reload and frozen:
        _report_error("--reload is not supported in the packaged executable")
        return 2
    app_window = bool(args.app) and not args.no_browser
    token_generated: str | None = None
    if (
        (frozen or app_window)
        and os.environ.get("JARVIS_DEV", "").strip() != "1"
        and not (os.environ.get("JARVIS_CLIENT_TOKEN") or "").strip()
    ):
        token_generated = secrets.token_urlsafe(32)
        os.environ["JARVIS_CLIENT_TOKEN"] = token_generated
    try:
        settings = load_settings()
    except ConfigError as exc:
        _report_error(f"configuration error: {exc}")
        return 2
    if settings.dev_mode:
        message = "warning: JARVIS_DEV=1 disables bearer auth; loopback only"
        if sys.stderr is not None:
            print(message, file=sys.stderr)
    port = _select_port(host, args.port) if frozen else args.port
    url = _browser_url(host, port)
    if frozen and _interactive_console():
        print(f"JARVIS: {url}", flush=True)
    if token_generated:
        if args.no_browser:
            if _interactive_console():
                print(
                    f"JARVIS_CLIENT_TOKEN for this run: {token_generated}",
                    file=sys.stderr,
                )
        elif _interactive_console():
            print(
                "A per-run client token was generated; the app window receives it automatically.",
                file=sys.stderr,
            )
    if not args.no_browser and (frozen or app_window or args.open_browser):
        _schedule_browser(url, token=token_generated, app_window=app_window)

    import uvicorn

    try:
        uvicorn.run(
            "jarvis.api:app",
            host=host,
            port=port,
            reload=args.reload and not frozen,
            log_level="info",
        )
    except Exception as exc:  # noqa: BLE001 - surface any startup failure in windowed builds
        _report_error(f"JARVIS failed to start: {type(exc).__name__}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
