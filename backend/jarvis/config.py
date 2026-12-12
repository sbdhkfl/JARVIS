"""Typed configuration, loaded from environment variables.

Secrets live only in memory: nothing here is ever logged or serialised.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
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
    model_config = ConfigDict(frozen=True, extra="forbid")

    providers: tuple[ProviderConfig, ...] = ()
    default_model: str | None = None
    request_timeout: float = Field(default=60.0, gt=0)
    client_token: str | None = None

    @field_validator("client_token")
    @classmethod
    def _token_strength(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if len(value) < 32:
            raise ValueError("JARVIS_CLIENT_TOKEN must be at least 32 characters")
        return value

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

    try:
        return Settings(
            providers=tuple(providers),
            default_model=(env.get("JARVIS_DEFAULT_MODEL") or "").strip() or None,
            request_timeout=timeout,
            client_token=(env.get("JARVIS_CLIENT_TOKEN") or "").strip() or None,
        )
    except ValidationError as exc:
        # Pydantic's default preview embeds the submitted value (T-118), which may be a URL
        # with a pasted credential. Build the message from location + validator text only,
        # and drop the exception chain so tracebacks cannot print the input either.
        raise ConfigError(f"invalid configuration: {_safe_errors(exc)}") from None
    except ValueError:
        raise ConfigError("invalid configuration: value rejected") from None


def _safe_errors(exc: ValidationError) -> str:
    parts: list[str] = []
    for error in exc.errors(include_input=False, include_url=False):
        location = ".".join(str(part) for part in error.get("loc", ())) or "config"
        parts.append(f"{location}: {error.get('msg', 'invalid value')}")
    return "; ".join(parts) or "validation failed"

