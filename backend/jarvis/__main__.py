"""JARVIS desktop server: `python -m jarvis` (T-117/R-1).

This is the only supported way to start the local server. It binds to loopback only and
refuses a non-loopback host before Uvicorn ever opens the socket: the request middleware and
the socket now enforce the same rule instead of leaving it to the operator's command line.
"""

from __future__ import annotations

import argparse
import sys

from .config import ConfigError, load_settings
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
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    host = local_host(args.host)
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    if settings.dev_mode:
        print("warning: JARVIS_DEV=1 disables bearer auth; loopback only", file=sys.stderr)

    import uvicorn

    uvicorn.run(
        "jarvis.api:app",
        host=host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
