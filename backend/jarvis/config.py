"""Typed configuration, loaded from environment variables.

Secrets live only in memory: nothing here is ever logged or serialised.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import (
    AliasChoices,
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


def _is_writable_dir(path: Path) -> bool:
    probe = path / f".jarvis-write-test-{os.getpid()}"
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def writable_state_dir(env: Mapping[str, str] | None = None) -> Path:
    """Return a writable data directory for this launch.

    Prefer per-user app-data, then the user's home, then the app folder. This keeps the
    portable/onedir app working even when AppData or temp directories are restricted.
    """
    env = os.environ if env is None else env
    explicit = (env.get("JARVIS_DATA_DIR") or "").strip()
    if explicit:
        return Path(explicit)
    if not getattr(sys, "frozen", False):
        return _PROJECT_ROOT / "data"
    candidates: list[Path] = []
    local_app_data = (env.get("LOCALAPPDATA") or "").strip()
    if local_app_data:
        candidates.append(Path(local_app_data) / "JARVIS" / "data")
    candidates.append(Path.home() / ".jarvis" / "data")
    try:
        candidates.append(Path(sys.executable).resolve().parent / "data")
    except OSError:
        pass
    for candidate in candidates:
        if _is_writable_dir(candidate):
            return candidate
    return candidates[0] if candidates else _PROJECT_ROOT / "data"


def _default_database_file(env: Mapping[str, str]) -> Path:
    return writable_state_dir(env) / "jarvis.db"


def _default_providers_file(env: Mapping[str, str]) -> Path:
    return writable_state_dir(env) / "providers.json"

# Pydantic >= 2.11 renamed populate-by-field-name to validate_by_name. Embedded callers
# (Settings(client_token=...)) must keep working on both; pytest skips unknown config keys
# with a warning, so the wrong name would otherwise turn off token validation silently.
if "validate_by_name" in ConfigDict.__annotations__:
    _SETTINGS_CONFIG = ConfigDict(frozen=True, extra="forbid", validate_by_name=True)
else:  # pragma: no cover - Pydantic < 2.11
    _SETTINGS_CONFIG = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)


class ConfigError(RuntimeError):
    """Configuration is invalid. Message is safe to surface (contains no secrets)."""


ProviderType = Literal["openai_compatible", "gemini"]


class ProviderConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    name: str
    provider_type: ProviderType = Field(
        default="openai_compatible",
        validation_alias=AliasChoices("type", "provider_type"),
    )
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
    # fills in `data/jarvis.db` under the repository (or the user's app-data directory for the
    # packaged executable), or JARVIS_DB_FILE when set.
    database_file: str | None = None
    # Local UI-managed provider settings (name/type/base_url/models/api_key). Loaded only
    # when no explicit providers were passed to create_app(); never exposed with secrets.
    providers_file: str | None = None
    # Retention defaults: runs, logged messages, and empty conversations older than these are
    # deleted on startup and every JARVIS_RETENTION_SWEEP_HOURS. Named or non-empty
    # conversations are never deleted automatically (they are the user's data).
    retention_runs_days: int = Field(default=30, ge=1)
    retention_messages_days: int = Field(default=180, ge=1)
    retention_sessions_days: int = Field(default=90, ge=1)
    retention_sweep_hours: float = Field(default=24.0, gt=0)

    # Mark VII: agent tool workspace, approvals, scheduler and optional SearxNG search backend.
    # None = derive a workspace next to the database (or a temporary folder for in-memory apps).
    workspace_dir: str | None = None
    tool_approval_timeout: float = Field(default=180.0, gt=0)
    scheduler_enabled: bool = True
    scheduler_interval: float = Field(default=20.0, gt=0)
    searxng_url: str | None = None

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

    searxng_raw = (env.get("JARVIS_SEARXNG_URL") or "").strip()
    if searxng_raw:
        try:
            searxng_raw = validate_base_url(searxng_raw)
        except ValueError as exc:
            raise ConfigError(f"JARVIS_SEARXNG_URL is invalid: {exc}") from None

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
            or str(_default_database_file(env)),
            providers_file=(env.get("JARVIS_PROVIDERS_FILE") or "").strip()
            or str(_default_providers_file(env)),
            workspace_dir=(env.get("JARVIS_WORKSPACE_DIR") or "").strip()
            or str(writable_state_dir(env) / "workspace"),
            tool_approval_timeout=float(env.get("JARVIS_TOOL_APPROVAL_TIMEOUT") or "180"),
            scheduler_enabled=(env.get("JARVIS_SCHEDULER") or "1").strip() != "0",
            searxng_url=searxng_raw or None,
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


def validate_provider_configs(items: Iterable[Mapping[str, Any]]) -> tuple[ProviderConfig, ...]:
    """Validate provider entries without echoing submitted values (secrets stay out of errors)."""
    try:
        configs = tuple(ProviderConfig.model_validate(item) for item in items)
    except ValidationError as exc:
        raise ConfigError(f"invalid provider configuration: {_safe_errors(exc)}") from None
    names = [cfg.name for cfg in configs]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ConfigError(f"duplicate provider names: {', '.join(duplicates)}")
    return configs


def _safe_errors(exc: ValidationError) -> str:
    parts: list[str] = []
    for error in exc.errors(include_input=False, include_url=False):
        location = ".".join(str(part) for part in error.get("loc", ())) or "config"
        parts.append(f"{location}: {error.get('msg', 'invalid value')}")
    return "; ".join(parts) or "validation failed"

