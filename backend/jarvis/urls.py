"""Base-URL validation shared by configuration and adapters.

Rejects credentials, query strings, fragments and invalid ports at both trust boundaries, so a
pasted `https://user:token@host/v1` cannot smuggle a secret into config, errors or descriptors.
"""

from __future__ import annotations

from urllib.parse import urlsplit


class UrlError(ValueError):
    """Invalid provider base URL. Message is safe to surface."""


def validate_base_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"}:
        raise UrlError("base_url must start with http:// or https://")
    if parts.username or parts.password:
        raise UrlError("base_url must not embed credentials")
    if parts.query or parts.fragment:
        raise UrlError("base_url must not contain a query or fragment")
    if not parts.hostname:
        raise UrlError("base_url must include a host")
    try:
        _ = parts.port  # raises on an invalid/non-numeric port
    except ValueError as exc:
        raise UrlError("base_url has an invalid port") from exc
    return value.rstrip("/")


def safe_endpoint_host(base_url: str) -> str | None:
    """Hostname plus port only: never userinfo, path, query or fragment."""
    parts = urlsplit(base_url)
    host = parts.hostname
    if not host:
        return None
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    return f"{host}:{parts.port}" if parts.port else host
