"""Small HTTP client for the desktop UI to talk to the in-process local server."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

import httpx


class JarvisApiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class ApiClient:
    def __init__(self, base_url: str, token: str | None = None, timeout: float = 90.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token or ""
        self.timeout = timeout

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers: dict[str, str] = {}
        if extra:
            headers.update(extra)
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    @staticmethod
    def _error_message(response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict) and error.get("message"):
                return str(error["message"])
            if body.get("detail"):
                return str(body["detail"])
        return f"Request failed (HTTP {response.status_code})"

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                response = client.request(
                    method,
                    path,
                    json=json_body,
                    headers=self._headers(headers),
                )
        except httpx.HTTPError as exc:
            raise JarvisApiError(f"JARVIS backend is unavailable: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise JarvisApiError(self._error_message(response), response.status_code)
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise JarvisApiError("JARVIS backend returned an invalid response") from exc

    def health(self) -> dict[str, Any]:
        result = self.request("GET", "/api/v1/health")
        return dict(result) if isinstance(result, dict) else {}

    def provider_settings(self) -> list[dict[str, Any]]:
        result = self.request("GET", "/api/v1/provider-settings")
        return list(result) if isinstance(result, list) else []

    def save_provider_settings(self, providers: list[dict[str, Any]]) -> list[dict[str, Any]]:
        result = self.request(
            "PUT",
            "/api/v1/provider-settings",
            json_body={"providers": providers},
        )
        return list(result) if isinstance(result, list) else []

    def models(self) -> list[dict[str, Any]]:
        result = self.request("GET", "/api/v1/models")
        return list(result) if isinstance(result, list) else []

    def providers(self) -> list[dict[str, Any]]:
        result = self.request("GET", "/api/v1/providers")
        return list(result) if isinstance(result, list) else []

    def events(self, limit: int = 100) -> list[dict[str, Any]]:
        result = self.request("GET", "/api/v1/events")
        items = list(result) if isinstance(result, list) else []
        return items[-limit:]

    def conversations(self) -> list[dict[str, Any]]:
        result = self.request("GET", "/conversations")
        if isinstance(result, dict):
            return list(result.get("items") or [])
        return []

    def conversation(self, session_id: str) -> dict[str, Any]:
        result = self.request("GET", f"/conversations/{session_id}")
        return dict(result) if isinstance(result, dict) else {}

    def create_conversation(self, title: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if title:
            body["title"] = title[:200]
        result = self.request("POST", "/conversations", json_body=body)
        return dict(result) if isinstance(result, dict) else {}

    def delete_conversation(self, session_id: str) -> None:
        self.request("DELETE", f"/conversations/{session_id}")

    def add_message(self, session_id: str, role: str, content: str) -> None:
        self.request(
            "POST",
            f"/conversations/{session_id}/messages",
            json_body={"role": role, "content": content[:400_000]},
        )

    def start_run(
        self,
        messages: list[dict[str, Any]],
        *,
        provider_id: str | None = None,
        model_id: str | None = None,
        stream: bool = True,
    ) -> dict[str, Any]:
        wire_messages: list[dict[str, Any]] = []
        for item in messages:
            wire: dict[str, Any] = {
                "role": item["role"],
                "content": [{"type": "text", "text": str(item.get("content") or "")}],
            }
            images = item.get("images")
            if isinstance(images, list) and images:
                wire["images"] = images
            wire_messages.append(wire)
        payload: dict[str, Any] = {
            "operation": "chat",
            "messages": wire_messages,
            "stream": stream,
        }
        if provider_id and model_id:
            payload["provider_id"] = provider_id
            payload["model_id"] = model_id
        result = self.request(
            "POST",
            "/api/v1/runs",
            json_body=payload,
            headers={"Idempotency-Key": uuid4().hex},
        )
        return dict(result) if isinstance(result, dict) else {}

    def cancel_run(self, run_id: str) -> None:
        self.request("POST", f"/api/v1/runs/{run_id}/cancel")

    def get_run(self, run_id: str) -> dict[str, Any]:
        result = self.request("GET", f"/api/v1/runs/{run_id}")
        return dict(result) if isinstance(result, dict) else {}

    def stream_run(
        self,
        events_url: str,
        on_delta: Callable[[str], None],
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Consume a run's SSE stream until a terminal event and return the final run snapshot."""
        headers = self._headers({"Accept": "text/event-stream"})
        event_type = ""
        final_event: dict[str, Any] | None = None
        try:
            with (
                httpx.Client(base_url=self.base_url, timeout=self.timeout) as client,
                client.stream("GET", events_url, headers=headers) as response,
            ):
                if response.status_code >= 400:
                    if response.status_code == 401:
                        raise JarvisApiError("Authentication failed", 401)
                    response.read()
                    raise JarvisApiError(self._error_message(response), response.status_code)
                for line in response.iter_lines():
                    if line.startswith("event:"):
                        event_type = line[6:].strip()
                    elif line.startswith("data:"):
                        raw = line[5:].strip()
                        try:
                            event = json.loads(raw)
                        except ValueError:
                            continue
                        if not isinstance(event, dict):
                            continue
                        if on_event is not None:
                            on_event(event)
                        kind = str(event.get("type") or event_type)
                        data = event.get("data") or {}
                        if kind == "run.delta" and isinstance(data, dict):
                            delta = data.get("delta")
                            if isinstance(delta, str) and delta:
                                on_delta(delta)
                        if kind in {"run.completed", "run.failed", "run.cancelled"}:
                            final_event = event
        except httpx.HTTPError as exc:
            raise JarvisApiError(
                f"Stream connection failed: {type(exc).__name__}"
            ) from exc
        run_id = ""
        if final_event and final_event.get("run_id"):
            run_id = str(final_event["run_id"])
        elif events_url:
            parts = events_url.rstrip("/").split("/")
            if len(parts) >= 2:
                run_id = parts[-2]
        if not run_id:
            raise JarvisApiError("Run stream ended without a run id")
        return self.get_run(run_id)

    def iter_events(self, events_url: str) -> Iterator[dict[str, Any]]:
        """Yield parsed SSE events for a run (used by tests/diagnostics)."""
        event_type = ""
        headers = self._headers({"Accept": "text/event-stream"})
        with (
            httpx.Client(base_url=self.base_url, timeout=self.timeout) as client,
            client.stream("GET", events_url, headers=headers) as response,
        ):
            for line in response.iter_lines():
                if line.startswith("event:"):
                    event_type = line[6:].strip()
                elif line.startswith("data:"):
                    try:
                        event = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    if isinstance(event, dict):
                        event.setdefault("type", event_type)
                        yield event
