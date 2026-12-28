from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient
from jarvis.api import create_app
from jarvis.config import Settings


def test_dashboard_is_served_at_root_without_external_assets(tmp_path: Path) -> None:
    app = create_app(
        settings=Settings(requests_per_minute=10_000, providers_file=str(tmp_path / "p.json"))
    )
    with TestClient(app) as client:
        response = client.get("/", headers={"origin": "http://testserver", "host": "testserver"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store"
    html = response.text
    assert "JARVIS" in html
    # Presets for the required remote and local providers are present.
    assert "NVIDIA API" in html
    assert "Gemini API" in html
    assert "Ollama (local)" in html
    assert "https://integrate.api.nvidia.com/v1" in html
    assert "https://generativelanguage.googleapis.com/v1beta" in html
    assert "http://localhost:11434/v1" in html
    # Self-contained page: no CDN, no external script/stylesheet tags.
    # The single <link> is an inline data: favicon (no network fetch).
    assert "<script src" not in html
    assert '<link rel="stylesheet"' not in html
    assert html.count("<link") == 1
    assert '<link rel="icon" href="data:image/svg+xml,' in html
    assert html.count("<script") == 1
    # The Mark VII cockpit talks to the implemented local API surface.
    assert "/api/v1/provider-settings" in html
    assert "/api/v1/assistant/chat" in html
    assert "/api/v1/approvals/" in html
    assert "/api/v1/agents" in html
    assert "/api/v1/knowledge" in html
    assert "/api/v1/memories" in html
    assert "/api/v1/tasks" in html
    assert "/api/v1/workspace" in html
    assert "/api/v1/export" in html
    assert "/api/v1/probe" in html
    # Mark VII surface: the cockpit renders the HUD shell and core views.
    assert "MARK VII" in html
    assert "Command Center" in html
    assert "Memory Vault" in html
    assert "Automations" in html
    assert "Artifacts" in html


def test_dashboard_consumes_the_packaged_app_launch_token(tmp_path: Path) -> None:
    """The desktop app opens `/#token=<run token>`; the cockpit must unlock and scrub it."""
    app = create_app(
        settings=Settings(requests_per_minute=10_000, providers_file=str(tmp_path / "p.json"))
    )
    with TestClient(app) as client:
        html = client.get("/").text

    assert "function consumeLaunchToken()" in html
    assert 'params.get("token")' in html
    assert 'sessionStorage.setItem("jarvis_token", token)' in html
    assert "history.replaceState" in html
    # Consumed before the first API call, so the cockpit is already unlocked when it bootstraps.
    assert html.index("try { consumeLaunchToken(); }") < html.index("try { await bootstrap(); }")


def test_dashboard_falls_back_to_pyinstaller_bundle_location(
    tmp_path: Path, monkeypatch
) -> None:
    import jarvis.api as api_module

    meipass = tmp_path / "meipass"
    bundle = meipass / "jarvis" / "web"
    bundle.mkdir(parents=True)
    (bundle / "index.html").write_text("<html>packaged dashboard</html>", encoding="utf-8")
    monkeypatch.setattr(api_module, "_WEB_INDEX", tmp_path / "missing.html")
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    app = create_app(
        settings=Settings(requests_per_minute=10_000, providers_file=str(tmp_path / "p.json"))
    )
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "packaged dashboard" in response.text


def test_dashboard_request_from_foreign_origin_is_rejected(tmp_path: Path) -> None:
    app = create_app(
        settings=Settings(requests_per_minute=10_000, providers_file=str(tmp_path / "p.json"))
    )
    with TestClient(app) as client:
        response = client.get(
            "/", headers={"origin": "http://evil.example", "host": "testserver"}
        )

    assert response.status_code == 403
    assert "Origin" in response.json()["detail"]
