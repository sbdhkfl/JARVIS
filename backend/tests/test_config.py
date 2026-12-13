from __future__ import annotations

import json
import traceback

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


def test_no_client_token_means_none() -> None:
    assert load_settings({"JARVIS_DEV": "1"}).client_token is None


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
