from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from jarvis.api import create_app
from jarvis.config import Settings


def make_client(tmp_path: Path, **settings) -> TestClient:
    settings.setdefault("requests_per_minute", 10_000)
    settings.setdefault("providers_file", str(tmp_path / "providers.json"))
    return TestClient(create_app(settings=Settings(**settings)))


NVIDIA_KEY = "nvapi-SECRET-SENTINEL-123456"
GEMINI_KEY = "gemini-SECRET-SENTINEL-123456"

PROVIDERS = {
    "providers": [
        {
            "name": "nvidia",
            "type": "openai_compatible",
            "base_url": "https://integrate.api.nvidia.com/v1",
            "api_key": NVIDIA_KEY,
            "models": ["meta/llama-3.3-70b-instruct"],
            "display_name": "NVIDIA API",
        },
        {
            "name": "gemini",
            "type": "gemini",
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "api_key": GEMINI_KEY,
            "models": ["gemini-2.0-flash"],
            "display_name": "Google Gemini API",
        },
        {
            "name": "ollama",
            "base_url": "http://localhost:11434/v1",
            "models": ["llama3.2"],
        },
    ]
}


def test_configure_nvidia_gemini_and_local_providers(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        saved = client.put("/api/v1/provider-settings", json=PROVIDERS)
        listed = client.get("/api/v1/provider-settings")
        providers = client.get("/api/v1/providers")
        models = client.get("/api/v1/models")
        health = client.get("/api/v1/health")

    assert saved.status_code == 200
    assert listed.status_code == 200
    assert providers.status_code == 200
    assert models.status_code == 200

    # Secrets are accepted once, persisted locally, and never returned by any API response.
    for response in (saved, listed, providers, models, health):
        assert NVIDIA_KEY not in response.text
        assert GEMINI_KEY not in response.text

    by_name = {entry["name"]: entry for entry in listed.json()}
    assert by_name["nvidia"]["has_api_key"] is True
    assert by_name["nvidia"]["type"] == "openai_compatible"
    assert by_name["gemini"]["has_api_key"] is True
    assert by_name["gemini"]["type"] == "gemini"
    assert by_name["ollama"]["has_api_key"] is False
    assert by_name["ollama"]["type"] == "openai_compatible"

    descriptors = {entry["provider_id"]: entry for entry in providers.json()}
    assert descriptors["nvidia"]["provider_type"] == "openai_compatible"
    assert descriptors["nvidia"]["endpoint_kind"] == "remote"
    assert descriptors["gemini"]["provider_type"] == "gemini"
    assert descriptors["gemini"]["endpoint_kind"] == "remote"
    assert descriptors["ollama"]["endpoint_kind"] == "local"

    model_pairs = {
        (entry["provider_id"], entry["model_id"]) for entry in models.json()
    }
    assert model_pairs == {
        ("nvidia", "meta/llama-3.3-70b-instruct"),
        ("gemini", "gemini-2.0-flash"),
        ("ollama", "llama3.2"),
    }
    assert health.json()["ready"] is True
    assert health.json()["subsystems"]["providers"]["count"] == 3


def test_provider_settings_survive_restart_and_keys_are_preserved(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        assert client.put("/api/v1/provider-settings", json=PROVIDERS).status_code == 200

    stored = json.loads((tmp_path / "providers.json").read_text(encoding="utf-8"))
    stored_by_name = {entry["name"]: entry for entry in stored}
    assert stored_by_name["nvidia"]["api_key"] == NVIDIA_KEY
    assert stored_by_name["gemini"]["api_key"] == GEMINI_KEY
    assert "api_key" not in stored_by_name["ollama"]

    with make_client(tmp_path) as restarted:
        listed = restarted.get("/api/v1/provider-settings")
        assert {entry["name"] for entry in listed.json()} == {"nvidia", "gemini", "ollama"}
        # Blank key on update keeps the saved key; explicit clear removes it.
        update = {
            "providers": [
                {
                    "name": "nvidia",
                    "type": "openai_compatible",
                    "base_url": "https://integrate.api.nvidia.com/v1",
                    "models": ["meta/llama-3.3-70b-instruct"],
                }
            ]
        }
        kept = restarted.put("/api/v1/provider-settings", json=update)
        assert kept.status_code == 200
        assert kept.json()[0]["has_api_key"] is True

        cleared = restarted.put(
            "/api/v1/provider-settings",
            json={
                "providers": [
                    {
                        "name": "nvidia",
                        "type": "openai_compatible",
                        "base_url": "https://integrate.api.nvidia.com/v1",
                        "models": ["meta/llama-3.3-70b-instruct"],
                        "clear_api_key": True,
                    }
                ]
            },
        )
        assert cleared.status_code == 200
        assert cleared.json()[0]["has_api_key"] is False

    stored = json.loads((tmp_path / "providers.json").read_text(encoding="utf-8"))
    assert "api_key" not in stored[0]


def test_provider_settings_validation_is_safe(tmp_path: Path) -> None:
    secret = "nvapi-SECRET-IN-URL-123456"
    with make_client(tmp_path) as client:
        duplicate = client.put(
            "/api/v1/provider-settings",
            json={
                "providers": [
                    {"name": "same", "base_url": "https://api.example.com/v1"},
                    {"name": "same", "base_url": "https://api.example.com/v1"},
                ]
            },
        )
        bad_url = client.put(
            "/api/v1/provider-settings",
            json={
                "providers": [
                    {
                        "name": "bad",
                        "base_url": f"https://user:{secret}@api.example.com/v1",
                    }
                ]
            },
        )
        bad_gemini = client.put(
            "/api/v1/provider-settings",
            json={
                "providers": [
                    {
                        "name": "gemini",
                        "type": "gemini",
                        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
                    }
                ]
            },
        )
        bad_type = client.put(
            "/api/v1/provider-settings",
            json={
                "providers": [
                    {"name": "p", "type": "telepathy", "base_url": "https://example.com/v1"}
                ]
            },
        )
        still_empty = client.get("/api/v1/provider-settings")

    assert duplicate.status_code == 400
    assert duplicate.json()["error"]["code"] == "invalid_request"
    assert "duplicate provider names" in duplicate.json()["error"]["message"]
    assert bad_url.status_code == 400
    assert secret not in bad_url.text
    assert bad_gemini.status_code == 400
    assert "native API root" in bad_gemini.json()["error"]["message"]
    assert bad_type.status_code == 422
    assert bad_type.json()["error"]["code"] == "invalid_request"
    assert still_empty.json() == []
    assert not (tmp_path / "providers.json").exists()


def test_provider_settings_require_client_token_when_auth_enabled(tmp_path: Path) -> None:
    token = "x" * 40
    with make_client(tmp_path, dev_mode=False, client_token=token) as client:
        unauthorized = client.get("/api/v1/provider-settings")
        unauthorized_put = client.put("/api/v1/provider-settings", json={"providers": []})
        authorized = client.get(
            "/api/v1/provider-settings", headers={"authorization": f"Bearer {token}"}
        )

    assert unauthorized.status_code == 401
    assert unauthorized_put.status_code == 401
    assert authorized.status_code == 200
    assert authorized.json() == []


def test_removing_all_providers_degrades_health_cleanly(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        assert client.put("/api/v1/provider-settings", json=PROVIDERS).status_code == 200
        removed = client.put("/api/v1/provider-settings", json={"providers": []})
        health = client.get("/api/v1/health")
        models = client.get("/api/v1/models")

    assert removed.status_code == 200
    assert removed.json() == []
    assert health.json()["ready"] is False
    assert health.json()["status"] == "degraded"
    assert models.json() == []
    assert json.loads((tmp_path / "providers.json").read_text(encoding="utf-8")) == []


def test_failed_save_keeps_previous_runtime_providers(tmp_path: Path) -> None:
    directory_path = tmp_path / "not-a-file"
    directory_path.mkdir()
    with make_client(tmp_path, providers_file=str(directory_path)) as client:
        failed = client.put(
            "/api/v1/provider-settings",
            json={"providers": [{"name": "ollama", "base_url": "http://localhost:11434/v1"}]},
        )
        providers = client.get("/api/v1/providers")

    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "provider_unavailable"
    assert providers.json() == []
