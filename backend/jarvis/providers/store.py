"""Local persistence for UI-managed provider settings.

The file is machine-local state under the app-data directory (never served, never committed).
API keys are written only here and in memory; public API responses expose only has_api_key.
"""

from __future__ import annotations

import json
import os
import secrets
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ..config import ConfigError, ProviderConfig, validate_provider_configs


def load_provider_configs(path: str | None) -> tuple[ProviderConfig, ...]:
    if not path:
        return ()
    file = Path(path)
    if not file.exists():
        return ()
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ConfigError("provider settings file could not be read") from None
    if not isinstance(raw, list):
        raise ConfigError("provider settings file must contain a JSON array")
    return validate_provider_configs(raw)


def save_provider_configs(path: str | None, configs: Sequence[ProviderConfig]) -> None:
    if not path:
        return
    file = Path(path)
    payload: list[dict[str, Any]] = []
    for cfg in configs:
        entry: dict[str, Any] = {
            "name": cfg.name,
            "type": cfg.provider_type,
            "base_url": cfg.base_url,
            "models": list(cfg.models),
        }
        if cfg.api_key is not None:
            entry["api_key"] = cfg.api_key
        if cfg.display_name is not None:
            entry["display_name"] = cfg.display_name
        if cfg.capabilities:
            entry["capabilities"] = cfg.capabilities
        payload.append(entry)

    temp = file.with_name(f".{file.name}.{secrets.token_hex(6)}.tmp")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        temp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, file)
    except OSError:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        raise ConfigError("provider settings could not be saved") from None
