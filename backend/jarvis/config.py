"""Typed configuration, loaded from environment variables.

Secrets live only in memory: nothing here is ever logged or serialised.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from .capabilities import validate_overrides
from .urls import validate_base_url

# backend/jarvis/config.py -> repository root
_PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Pydantic >= 2.11 renamed populate-by-field-name to validate_by_name. Embedded callers
# (Settings(client_token=...)) must keep working on both; pytest skips unknown config keys
# with a warning, so the wrong name would otherwise turn off token validation silently.
if "validate_by_name" in ConfigDict.__annotations__:
    _SETTINGS_CONFIG = ConfigDict(frozen=True, extra="forbid", validate_by_name=True)
else:  # pragma: no cover - Pydantic < 2.11
    _SETTINGS_CONFIG = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)


class ConfigError(RuntimeError):
    """Configuration is invalid. Message is safe to surface (contains no secrets)."""


class ProviderConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    base_url: str
    api_key: str | None = None
    models: tuple[str, ...] = ()
    display_name: str | None = None
    # model_id -> capability name -> true/false/null. Anything omitted keeps the
    # adapter-static value (see capabilities.py).
    capabilities: dict[str, dict[str, bool | None]] = {}

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("provider name must not be blank")
        return value

    @field_validator("base_url")
    @classmethod
    def _http_url(cls, value: str) -> str:
        return validate_base_url(value)

    @model_validator(mode="after")
    def _capabilities_reference_known_models(self) -> ProviderConfig:
        validate_overrides(self.capabilities, self.models)
        return self


class Settings(BaseModel):
    model_config = _SETTINGS_CONFIG

    providers: tuple[ProviderConfig, ...] = ()
    default_model: str | None = None
    request_timeout: float = Field(default=60.0, gt=0)
    client_token: str | None = None
    # Programmatic construction defaults to an explicit auth bypass for tests/embedded use.
    # The API still rejects non-loopback peers and non-local Host/Origin values.
    dev_mode: bool = True
    requests_per_minute: int = Field(default=120, ge=1, le=10_000)
    max_concurrent_requests: int = Field(default=20, ge=1, le=1_000)

    # Storage (T-102). None = an in-memory database (tests and embedded use); load_settings()
    # fills in `data/jarvis.db` under the repository, or JARVIS_DB_FILE when set.
    database_file: str | None = None
    # Retention defaults: runs, logged messages, and empty conversations older than these are
    # deleted on startup and every JARVIS_RETENTION_SWEEP_HOURS. Named or non-empty
    # conversations are never deleted automatically (they are the user's data).
    retention_runs_days: int = Field(default=30, ge=1)
    retention_messages_days: int = Field(default=180, ge=1)
    retention_sessions_days: int = Field(default=90, ge=1)
    retention_sweep_hours: float = Field(default=24.0, gt=0)

    @field_validator("client_token")
    @classmethod
    def _token_strength(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if len(value) < 32:
            raise ValueError("JARVIS_CLIENT_TOKEN must be at least 32 characters")
        return value

    @model_validator(mode="after")
    def _auth_required_unless_dev(self) -> Settings:
        if self.client_token is None and not self.dev_mode:
            raise ValueError(
                "JARVIS_CLIENT_TOKEN is required unless JARVIS_DEV=1 enables development mode"
            )
        return self

    @field_validator("providers")
    @classmethod
    def _unique_names(cls, value: tuple[ProviderConfig, ...]) -> tuple[ProviderConfig, ...]:
        names = [p.name for p in value]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise ValueError(f"duplicate provider names: {', '.join(duplicates)}")
        return value


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build Settings from ``JARVIS_*`` environment variables.

    ``JARVIS_PROVIDERS`` is a JSON array of
    ``{"name", "base_url", "api_key"?, "models"?}`` objects.
    With no providers configured the API still starts; chat returns 503.
    """
    env = os.environ if env is None else env
    raw = (env.get("JARVIS_PROVIDERS") or "").strip()

    providers: Any = []
    if raw:
        try:
            providers = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"JARVIS_PROVIDERS is not valid JSON: {exc.msg}") from exc
        if not isinstance(providers, list):
            raise ConfigError("JARVIS_PROVIDERS must be a JSON array")

    timeout_raw = (env.get("JARVIS_REQUEST_TIMEOUT") or "").strip()
    try:
        timeout = float(timeout_raw) if timeout_raw else 60.0
    except ValueError as exc:
        raise ConfigError("JARVIS_REQUEST_TIMEOUT must be a number of seconds") from exc

    rate_raw = (env.get("JARVIS_RATE_LIMIT_PER_MINUTE") or "").strip()
    concurrency_raw = (env.get("JARVIS_MAX_CONCURRENT_REQUESTS") or "").strip()
    try:
        rate_limit = int(rate_raw) if rate_raw else 120
        max_concurrent = int(concurrency_raw) if concurrency_raw else 20
    except ValueError as exc:
        raise ConfigError(
            "JARVIS_RATE_LIMIT_PER_MINUTE and JARVIS_MAX_CONCURRENT_REQUESTS must be integers"
        ) from exc

    try:
        return Settings(
            providers=tuple(providers),
            default_model=(env.get("JARVIS_DEFAULT_MODEL") or "").strip() or None,
            request_timeout=timeout,
            client_token=(env.get("JARVIS_CLIENT_TOKEN") or "").strip() or None,
            dev_mode=(env.get("JARVIS_DEV") or "").strip() == "1",
            requests_per_minute=rate_limit,
            max_concurrent_requests=max_concurrent,
            database_file=(env.get("JARVIS_DB_FILE") or "").strip()
            or str(_PROJECT_ROOT / "data" / "jarvis.db"),
        )
    except ValidationError as exc:
        # Pydantic's default preview embeds the submitted value (T-118), which may be a URL
        # with a pasted credential. Build the message from location + validator text only.
        message = f"invalid configuration: {_safe_errors(exc)}"
    except ValueError:
        message = "invalid configuration: value rejected"
    # Raised outside the except block so neither __cause__ nor __context__ holds the
    # ValidationError: no traceback, repr or debugger can print the rejected input.
    raise ConfigError(message)


def _safe_errors(exc: ValidationError) -> str:
    parts: list[str] = []
    for error in exc.errors(include_input=False, include_url=False):
        location = ".".join(str(part) for part in error.get("loc", ())) or "config"
        parts.append(f"{location}: {error.get('msg', 'invalid value')}")
    return "; ".join(parts) or "validation failed"

