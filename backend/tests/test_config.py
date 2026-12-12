from __future__ import annotations

import json

import pytest

from jarvis.config import ConfigError, load_settings


def test_empty_env_yields_no_providers() -> None:
    settings = load_settings({})
    assert settings.providers == ()
    assert settings.default_model is None
    assert settings.request_timeout == 60.0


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
    settings = load_settings(env)

    assert settings.providers[0].name == "ollama"
    assert settings.providers[0].models == ("llama3.2",)
    assert settings.default_model == "ollama/llama3.2"
    assert settings.request_timeout == 15.0


def test_base_url_trailing_slash_is_normalised() -> None:
    env = {"JARVIS_PROVIDERS": json.dumps([{"name": "x", "base_url": "https://example.com/v1/"}])}
    assert load_settings(env).providers[0].base_url == "https://example.com/v1"


def test_invalid_json_is_rejected() -> None:
    with pytest.raises(ConfigError, match="not valid JSON"):
        load_settings({"JARVIS_PROVIDERS": "{nope"})


def test_non_array_providers_rejected() -> None:
    with pytest.raises(ConfigError, match="must be a JSON array"):
        load_settings({"JARVIS_PROVIDERS": '{"name": "x"}'})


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
        load_settings(env)


def test_bad_base_url_rejected() -> None:
    env = {"JARVIS_PROVIDERS": json.dumps([{"name": "a", "base_url": "ftp://a"}])}
    with pytest.raises(ConfigError):
        load_settings(env)


def test_unknown_provider_key_rejected() -> None:
    env = {"JARVIS_PROVIDERS": json.dumps([{"name": "a", "base_url": "http://a/v1", "which": 1}])}
    with pytest.raises(ConfigError):
        load_settings(env)


def test_bad_timeout_rejected() -> None:
    with pytest.raises(ConfigError, match="JARVIS_REQUEST_TIMEOUT"):
        load_settings({"JARVIS_REQUEST_TIMEOUT": "soon"})
