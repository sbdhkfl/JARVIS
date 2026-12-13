from __future__ import annotations

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from jarvis.api import create_app
from jarvis.config import Settings
from jarvis.errors import validation_error_handler
from pydantic import BaseModel, Field

from .conftest import FakeProvider


# module level: `from __future__ import annotations` cannot resolve a class defined inside a test
class _Body(BaseModel):
    name: str = Field(min_length=1)


def chat_body(content: str = "hello") -> dict:
    return {"messages": [{"role": "user", "content": content}]}


def test_v1_health_ok_with_provider(app) -> None:
    with TestClient(app) as client:
        body = client.get("/api/v1/health").json()

    assert body["status"] == "ok"
    assert body["ready"] is True
    assert body["subsystems"]["providers"] == {"count": 1, "status": "configured"}


def test_v1_health_degraded_without_providers() -> None:
    with TestClient(create_app(settings=Settings(), providers=[])) as client:
        body = client.get("/api/v1/health").json()

    assert body["status"] == "degraded"
    assert body["ready"] is False


def test_v1_providers_descriptor_has_no_secrets() -> None:
    app = create_app(
        settings=Settings(),
        providers=[FakeProvider("local-one", ("m1",))],
    )
    with TestClient(app) as client:
        body = client.get("/api/v1/providers").json()

    assert body == [
        {
            "provider_id": "local-one",
            "provider_type": "fake",
            "adapter_version": "0.0.0",
            "display_name": None,
            "endpoint_kind": "local",
            "endpoint_host": None,
            "status": "configured",
        }
    ]
    assert "api_key" not in str(body)


def test_v1_models_lists_capabilities_with_evidence(app) -> None:
    with TestClient(app) as client:
        body = client.get("/api/v1/models").json()

    assert len(body) == 1
    assert body[0]["provider_id"] == "fake"
    assert body[0]["model_id"] == "fake-1"
    streaming = body[0]["capabilities"]["streaming"]
    assert streaming["supported"] is True
    assert streaming["evidence"]["source"] == "adapter_static"
    # Implemented by our adapter, never presented as verified against a real vendor.
    assert streaming["evidence"]["confidence"] == "reported"
    assert body[0]["capabilities"]["vision"]["supported"] is False


def test_v1_models_filters_by_provider() -> None:
    app = create_app(
        settings=Settings(),
        providers=[FakeProvider("a", ("m1",)), FakeProvider("b", ("m2", "m3"))],
    )
    with TestClient(app) as client:
        body = client.get("/api/v1/models", params={"provider_id": "b"}).json()

    assert [m["model_id"] for m in body] == ["m2", "m3"]


def test_v1_models_unknown_provider_uses_error_envelope(app) -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/models", params={"provider_id": "ghost"}, headers={"x-correlation-id": "trace-7"})

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["correlation_id"] == "trace-7"
    assert error["retryable"] is False
    assert response.headers["x-correlation-id"] == "trace-7"


def test_v1_unknown_route_uses_error_envelope(app) -> None:
    with TestClient(app) as client:
        response = client.post("/api/v1/chat", json={"messages": []})

    assert response.status_code in (404, 405)
    assert response.json()["error"]["code"] in ("not_found", "invalid_request")


def test_v1_validation_error_uses_envelope() -> None:
    mini = FastAPI()
    mini.add_exception_handler(RequestValidationError, validation_error_handler)

    @mini.post("/api/v1/check")
    async def check(body: _Body) -> dict:
        return {"name": body.name}

    with TestClient(mini) as client:
        response = client.post("/api/v1/check", json={"name": ""})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert "name" in response.json()["error"]["message"]


def test_legacy_validation_keeps_default_shape() -> None:
    mini = FastAPI()
    mini.add_exception_handler(RequestValidationError, validation_error_handler)


    @mini.post("/check")
    async def check(body: _Body) -> dict:
        return {"name": body.name}

    with TestClient(mini) as client:
        response = client.post("/check", json={"name": ""})

    assert response.status_code == 422
    assert "detail" in response.json()
    assert "error" not in response.json()


def test_correlation_id_is_generated_when_missing(app) -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert len(response.headers["x-correlation-id"]) == 32


def test_correlation_id_replaces_unsafe_value(app) -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health", headers={"x-correlation-id": "bad value; drop table"})

    assert response.headers["x-correlation-id"] != "bad value; drop table"
    assert len(response.headers["x-correlation-id"]) == 32


def test_legacy_error_format_is_unchanged(app) -> None:
    with TestClient(app) as client:
        response = client.post("/chat", json={"messages": [{"role": "user", "content": "hi"}], "model": "ghost/x"})

    assert response.status_code == 400
    assert "detail" in response.json()
    assert "error" not in response.json()


def test_message_count_limit_enforced(app) -> None:
    body = {"messages": [{"role": "user", "content": "hi"} for _ in range(201)]}
    with TestClient(app) as client:
        response = client.post("/chat", json=body)

    assert response.status_code == 422


def test_total_content_budget_enforced(app) -> None:
    big = "x" * 100_000
    body = {"messages": [{"role": "user", "content": big} for _ in range(5)]}
    with TestClient(app) as client:
        response = client.post("/chat", json=body)

    assert response.status_code == 422

