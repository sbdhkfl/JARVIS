"""PyInstaller entry point for the standalone JARVIS desktop app."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path


def _redirect_windowed_streams() -> None:
    """PyInstaller windowed builds have no console streams; keep logs in app-data instead."""
    if not getattr(sys, "frozen", False):
        return
    if sys.stdout is not None and sys.stderr is not None:
        return
    data_dir = None
    try:
        from jarvis.config import writable_state_dir

        data_dir = writable_state_dir()
    except Exception:  # noqa: BLE001 - best-effort logging fallback
        data_dir = Path(sys.executable).resolve().parent / "data"
    log_path = data_dir / "jarvis.log"
    stream = None
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        stream = open(log_path, "w", encoding="utf-8", buffering=1)  # noqa: SIM115
    except OSError:
        try:
            stream = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        except OSError:
            stream = None
    if stream is not None:
        sys.stdout = stream
        sys.stderr = stream
    os.environ["JARVIS_WINDOWED"] = "1"


def _run_server() -> int:
    from jarvis.__main__ import main as server_main

    return server_main()


def _run_desktop() -> int:
    try:
        from jarvis.desktop.app import main as desktop_main

        return desktop_main()
    except Exception:
        logging.getLogger("jarvis.entry").exception("desktop startup failed; falling back")
        return _run_server()


_redirect_windowed_streams()

# Default: start the local server and open the Mark VII cockpit as a native app window.
# `--desktop` opts into the legacy PySide6 shell (optional, ships only with the `desktop` extra).
if len(sys.argv) > 1 and sys.argv[1] == "--desktop":
    sys.argv = sys.argv[:1]
    raise SystemExit(_run_desktop())
raise SystemExit(_run_server())
