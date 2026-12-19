from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

import pytest
from jarvis.config import ConfigError, Settings, load_settings
from pydantic import ValidationError

# Explicit development auth bypass: production startup requires JARVIS_CLIENT_TOKEN.
DEV = {"JARVIS_DEV": "1"}


def load(env: dict[str, str]):
    return load_settings({**DEV, **env})


def test_empty_env_yields_no_providers() -> None:
    settings = load({})
    assert settings.providers == ()
    assert settings.default_model is None
    assert settings.request_timeout == 60.0
    assert settings.dev_mode is True


def test_token_is_required_without_dev_mode() -> None:
    with pytest.raises(ConfigError, match="JARVIS_CLIENT_TOKEN is required"):
        load_settings({})


def test_dev_flag_allows_no_token() -> None:
    settings = load_settings({"JARVIS_DEV": "1"})
    assert settings.client_token is None
    assert settings.dev_mode is True


def test_token_alone_is_enough() -> None:
    settings = load_settings({"JARVIS_CLIENT_TOKEN": "x" * 40})
    assert settings.client_token == "x" * 40
    assert settings.dev_mode is False


def test_providers_parsed_from_json() -> None:
    env = {
        "JARVIS_PROVIDERS": json.dumps(
            [
                {
                    "name": "ollama",
                    "base_url": "http://localhost:11434/v1",
                    "models": ["llama3.2"],
                }
            ]
        ),
        "JARVIS_DEFAULT_MODEL": "ollama/llama3.2",
        "JARVIS_REQUEST_TIMEOUT": "15",
    }
    settings = load(env)

    assert settings.providers[0].name == "ollama"
    assert settings.providers[0].models == ("llama3.2",)
    assert settings.default_model == "ollama/llama3.2"
    assert settings.request_timeout == 15.0


def test_base_url_trailing_slash_is_normalised() -> None:
    env = {"JARVIS_PROVIDERS": json.dumps([{"name": "x", "base_url": "https://example.com/v1/"}])}
    assert load(env).providers[0].base_url == "https://example.com/v1"


def test_invalid_json_is_rejected() -> None:
    with pytest.raises(ConfigError, match="not valid JSON"):
        load({"JARVIS_PROVIDERS": "{nope"})


def test_non_array_providers_rejected() -> None:
    with pytest.raises(ConfigError, match="must be a JSON array"):
        load({"JARVIS_PROVIDERS": '{"name": "x"}'})


def test_duplicate_provider_names_rejected() -> None:
    env = {
        "JARVIS_PROVIDERS": json.dumps(
            [
                {"name": "a", "base_url": "http://a/v1"},
                {"name": "a", "base_url": "http://b/v1"},
            ]
        )
    }
    with pytest.raises(ConfigError, match="duplicate provider names"):
        load(env)


def test_bad_base_url_rejected() -> None:
    env = {"JARVIS_PROVIDERS": json.dumps([{"name": "a", "base_url": "ftp://a"}])}
    with pytest.raises(ConfigError):
        load(env)


def test_unknown_provider_key_rejected() -> None:
    env = {"JARVIS_PROVIDERS": json.dumps([{"name": "a", "base_url": "http://a/v1", "which": 1}])}
    with pytest.raises(ConfigError):
        load(env)


def test_bad_timeout_rejected() -> None:
    with pytest.raises(ConfigError, match="JARVIS_REQUEST_TIMEOUT"):
        load({"JARVIS_REQUEST_TIMEOUT": "soon"})


def test_capability_overrides_are_parsed() -> None:
    env = {
        "JARVIS_PROVIDERS": json.dumps(
            [
                {
                    "name": "p",
                    "base_url": "http://localhost:11434/v1",
                    "models": ["m"],
                    "capabilities": {"m": {"streaming": True, "vision": None}},
                }
            ]
        )
    }
    assert load(env).providers[0].capabilities == {"m": {"streaming": True, "vision": None}}


def test_capability_for_unlisted_model_is_rejected() -> None:
    env = {
        "JARVIS_PROVIDERS": json.dumps(
            [
                {
                    "name": "p",
                    "base_url": "http://localhost:11434/v1",
                    "models": ["m"],
                    "capabilities": {"other": {"streaming": True}},
                }
            ]
        )
    }
    with pytest.raises(ConfigError, match="unknown model"):
        load(env)


def test_unknown_capability_name_is_rejected() -> None:
    env = {
        "JARVIS_PROVIDERS": json.dumps(
            [
                {
                    "name": "p",
                    "base_url": "http://localhost:11434/v1",
                    "models": ["m"],
                    "capabilities": {"m": {"telepathy": True}},
                }
            ]
        )
    }
    with pytest.raises(ConfigError, match="unknown capability"):
        load(env)


def test_provider_url_with_credentials_rejected() -> None:
    env = {"JARVIS_PROVIDERS": json.dumps([{"name": "p", "base_url": "https://u:p@x/v1"}])}
    with pytest.raises(ConfigError, match="must not embed credentials"):
        load(env)


def test_provider_url_with_query_rejected() -> None:
    env = {"JARVIS_PROVIDERS": json.dumps([{"name": "p", "base_url": "https://x/v1?key=1"}])}
    with pytest.raises(ConfigError, match="query or fragment"):
        load(env)


def test_short_client_token_rejected() -> None:
    with pytest.raises(ConfigError, match="at least 32 characters"):
        load({"JARVIS_CLIENT_TOKEN": "too-short"})


def test_client_token_loaded_from_env() -> None:
    assert load_settings({"JARVIS_CLIENT_TOKEN": "x" * 40}).client_token == "x" * 40


def test_local_request_limits_loaded_from_env() -> None:
    settings = load_settings(
        {
            "JARVIS_CLIENT_TOKEN": "x" * 40,
            "JARVIS_RATE_LIMIT_PER_MINUTE": "45",
            "JARVIS_MAX_CONCURRENT_REQUESTS": "6",
        }
    )
    assert settings.requests_per_minute == 45
    assert settings.max_concurrent_requests == 6


def test_invalid_local_request_limits_rejected() -> None:
    with pytest.raises(ConfigError, match="requests_per_minute"):
        load_settings({"JARVIS_CLIENT_TOKEN": "x" * 40, "JARVIS_RATE_LIMIT_PER_MINUTE": "0"})
    with pytest.raises(ConfigError, match="must be integers"):
        load_settings({"JARVIS_CLIENT_TOKEN": "x" * 40, "JARVIS_MAX_CONCURRENT_REQUESTS": "many"})


def test_provider_type_is_parsed_and_defaults_to_openai_compatible() -> None:
    env = {
        "JARVIS_PROVIDERS": json.dumps(
            [
                {
                    "name": "gemini",
                    "type": "gemini",
                    "base_url": "https://generativelanguage.googleapis.com/v1beta",
                    "models": ["gemini-2.0-flash"],
                },
                {"name": "ollama", "base_url": "http://localhost:11434/v1"},
            ]
        )
    }
    settings = load(env)
    assert settings.providers[0].provider_type == "gemini"
    assert settings.providers[1].provider_type == "openai_compatible"


def test_unknown_provider_type_is_rejected() -> None:
    env = {
        "JARVIS_PROVIDERS": json.dumps(
            [{"name": "p", "type": "telepathy", "base_url": "https://api.example.com/v1"}]
        )
    }
    with pytest.raises(ConfigError, match=r"providers\.0\.type"):
        load(env)


def test_providers_file_defaults_and_env_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert load_settings({"JARVIS_DEV": "1"}).providers_file == str(
        Path(__file__).resolve().parents[2] / "data" / "providers.json"
    )
    explicit = tmp_path / "providers.json"
    settings = load_settings({"JARVIS_DEV": "1", "JARVIS_PROVIDERS_FILE": str(explicit)})
    assert settings.providers_file == str(explicit)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    frozen = load_settings({"JARVIS_DEV": "1", "LOCALAPPDATA": str(tmp_path)})
    assert frozen.providers_file == str(tmp_path / "JARVIS" / "data" / "providers.json")


def test_no_client_token_means_none() -> None:
    assert load_settings({"JARVIS_DEV": "1"}).client_token is None


def test_frozen_executable_uses_durable_local_app_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    settings = load_settings({"JARVIS_DEV": "1", "LOCALAPPDATA": str(tmp_path)})
    assert settings.database_file == str(tmp_path / "JARVIS" / "data" / "jarvis.db")


def test_frozen_executable_without_localappdata_uses_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    settings = load_settings({"JARVIS_DEV": "1"})
    assert settings.database_file == str(tmp_path / ".jarvis" / "data" / "jarvis.db")


def test_database_file_env_overrides_frozen_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    explicit = tmp_path / "custom.db"
    settings = load_settings({"JARVIS_DEV": "1", "JARVIS_DB_FILE": str(explicit)})
    assert settings.database_file == str(explicit)


def test_programmatic_settings_still_validate_field_names() -> None:
    # Pydantic >= 2.11 needs validate_by_name for these keywords; without it the token
    # length check would silently stop firing (config.py picks the right key per version).
    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings(client_token="too-short")
    with pytest.raises(ValidationError, match="JARVIS_CLIENT_TOKEN is required"):
        Settings(dev_mode=False)
    assert Settings(client_token="x" * 32).client_token == "x" * 32


def test_config_error_does_not_leak_embedded_url_secret() -> None:
    secret = "sk-live-SENTINEL-0123456789abcdef"
    env = {
        "JARVIS_PROVIDERS": json.dumps(
            [{"name": "p", "base_url": f"https://user:{secret}@api.internal.example/v1"}]
        )
    }
    with pytest.raises(ConfigError) as caught:
        load(env)

    text = str(caught.value) + repr(caught.value)
    assert secret not in text
    assert "api.internal.example" not in text
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None
    assert secret not in "".join(traceback.format_exception(caught.value))
    assert "must not embed credentials" in text


def test_config_error_does_not_leak_short_secret() -> None:
    env = {
        "JARVIS_PROVIDERS": json.dumps(
            [{"name": "p", "base_url": "https://u:p@ss@api.internal.example/v1"}]
        )
    }
    with pytest.raises(ConfigError) as caught:
        load(env)

    assert "api.internal.example" not in str(caught.value)
    assert "p@ss" not in str(caught.value)
    assert caught.value.__context__ is None


def test_config_error_has_no_exception_context() -> None:
    env = {"JARVIS_PROVIDERS": json.dumps([{"name": "p", "base_url": "ftp://x/v1"}])}
    with pytest.raises(ConfigError) as caught:
        load(env)

    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def test_frozen_app_falls_back_to_its_own_folder_when_appdata_and_home_blocked(
    tmp_path, monkeypatch
):
    from jarvis import config

    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")
    home_file = tmp_path / "home-file"
    home_file.write_text("not a directory", encoding="utf-8")
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    exe = app_dir / "JARVIS.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(Path, "home", lambda: home_file)
    assert config.writable_state_dir({"LOCALAPPDATA": str(blocked)}) == app_dir / "data"


def test_writable_state_dir_respects_explicit_data_dir(monkeypatch):
    from jarvis import config

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert config.writable_state_dir({"JARVIS_DATA_DIR": "/tmp/custom-jarvis"}) == Path(
        "/tmp/custom-jarvis"
    )
