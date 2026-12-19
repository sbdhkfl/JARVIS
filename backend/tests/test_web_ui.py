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
    # Self-contained page: no CDN, no external script/link tags.
    assert "<script src" not in html
    assert "<link" not in html
    # The page talks only to the implemented local API surface.
    assert "/api/v1/provider-settings" in html
    assert "/api/v1/runs" in html
    assert "/api/v1/ws-ticket" in html
    assert "/conversations" in html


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
