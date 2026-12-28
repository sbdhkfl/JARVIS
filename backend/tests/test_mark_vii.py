"""Mark VII acceptance tests: knowledge, tools, agents, assistant loop, automations, cockpit API."""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from conftest import FakeProvider
from fastapi.testclient import TestClient
from jarvis.agents import BUILTIN_AGENTS, get_agent, list_agents
from jarvis.api import create_app
from jarvis.assistant import (
    AssistantRequest,
    AssistantService,
    parse_tool_action,
)
from jarvis.automation import (
    ScheduleError,
    TaskScheduler,
    compute_next_run,
    validate_schedule,
)
from jarvis.config import Settings
from jarvis.knowledge import BM25Index, chunk_text, rank_items, tokenize
from jarvis.providers.base import (
    ChatRequest,
    ChatResponse,
    ChatStreamEvent,
)
from jarvis.storage import SqliteStore
from jarvis.tools import (
    ToolContext,
    ToolError,
    build_tool_registry,
    ensure_public_url,
    extract_html_text,
    safe_calculate,
)

PNG_B64 = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 32).decode()


def fast_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "requests_per_minute": 10_000,
        "providers_file": str(tmp_path / "providers.json"),
        "scheduler_enabled": False,
        "workspace_dir": str(tmp_path / "workspace"),
    }
    values.update(overrides)
    return Settings(**values)


class ScriptedProvider(FakeProvider):
    """Returns scripted replies in order, chunked so streaming logic is exercised."""

    def __init__(
        self,
        replies: list[str],
        *,
        name: str = "fake",
        models: tuple[str, ...] = ("fake-1", "fake-2"),
    ) -> None:
        super().__init__(name=name, models=models, reply="")
        self._replies = list(replies)
        self.requests: list[ChatRequest] = []

    def _next(self, request: ChatRequest) -> str:
        self.requests.append(request)
        self.calls.append(request)
        if self._replies:
            return self._replies.pop(0)
        return "default answer"

    async def stream_chat(self, request: ChatRequest) -> AsyncIterator[ChatStreamEvent]:
        text = self._next(request)
        for index in range(0, len(text), 5):
            yield ChatStreamEvent(delta=text[index : index + 5])
        yield ChatStreamEvent(delta="", usage={"total_tokens": 9}, model=request.model)

    async def chat(self, request: ChatRequest) -> ChatResponse:
        text = self._next(request)
        return ChatResponse(
            provider=self.name, model=request.model, content=text, usage={"total_tokens": 9}
        )


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in text.strip().split("\n\n"):
        name = ""
        data: dict[str, Any] | None = None
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        if name and data is not None:
            events.append((name, data))
    return events


def make_client(
    tmp_path: Path, provider: FakeProvider, **settings_overrides: Any
) -> TestClient:
    app = create_app(
        settings=fast_settings(tmp_path, **settings_overrides),
        providers=[provider],
    )
    return TestClient(app)


# --------------------------------------------------------------------------- knowledge


def test_chunk_text_and_rank_items() -> None:
    text = ("First paragraph about orbital mechanics and rockets. " * 12) + "\n\n" + (
        "Second paragraph about gardening tomatoes and soil. " * 12
    )
    chunks = chunk_text(text, max_chars=420, overlap_chars=60)
    assert len(chunks) >= 2
    assert all(chunk.strip() for chunk in chunks)
    items = [{"id": index, "content": chunk} for index, chunk in enumerate(chunks)]
    ranked = rank_items("gardening tomatoes soil", items, limit=2)
    assert ranked
    assert "tomato" in ranked[0].item["content"].lower()

    index = BM25Index([tokenize(item["content"]) for item in items])
    hits = index.search("orbital rockets", limit=3)
    assert hits
    assert "rocket" in items[hits[0][0]]["content"].lower()


def test_rank_items_handles_empty_and_unmatched() -> None:
    assert rank_items("anything", [], limit=3) == []
    assert rank_items("", [{"content": "hello world"}], limit=3) == []


# --------------------------------------------------------------------------- tools


def test_tool_registry_has_expected_tools_and_safe_calculator() -> None:
    registry = build_tool_registry()
    names = registry.names()
    expected = {
        "get_datetime",
        "calculator",
        "web_search",
        "web_fetch",
        "knowledge_search",
        "list_memories",
        "save_memory",
        "workspace_list",
        "workspace_read",
        "workspace_write",
        "run_python",
    }
    assert expected <= set(names)
    assert safe_calculate("(2 + 3) * 4") == 20
    assert safe_calculate("sqrt(81) + 1") == 10
    with pytest.raises(ToolError):
        safe_calculate("__import__('os').system('echo hacked')")
    with pytest.raises(ToolError):
        safe_calculate("2 ** 999999")


async def test_workspace_tools_and_traversal_refusal(tmp_path: Path) -> None:
    store = SqliteStore(":memory:")
    store.migrate()
    workspace = tmp_path / "ws"
    context = ToolContext(storage=store, workspace=workspace)
    registry = build_tool_registry()

    ok, text = await registry.execute(
        "workspace_write", {"path": "notes/todo.txt", "content": "ship it"}, context
    )
    assert ok and "notes/todo.txt" in text
    ok, text = await registry.execute("workspace_read", {"path": "notes/todo.txt"}, context)
    assert ok and text == "ship it"
    ok, text = await registry.execute("workspace_list", {}, context)
    assert ok and "notes/todo.txt" in text

    ok, text = await registry.execute("workspace_read", {"path": "../secret.txt"}, context)
    assert not ok
    ok, text = await registry.execute("workspace_write", {"path": "/abs.txt", "content": "x"}, context)
    assert not ok
    ok, text = await registry.execute("workspace_read", {"path": "C:/Windows/win.ini"}, context)
    assert not ok

    ok, text = await registry.execute("run_python", {"code": "print(6 * 7)"}, context)
    assert ok and "42" in text

    ok, text = await registry.execute("calculator", {"expression": "6 * 7"}, context)
    assert ok and text.endswith("= 42")


async def test_ssrf_guard_blocks_local_targets(tmp_path: Path) -> None:
    store = SqliteStore(":memory:")
    store.migrate()
    context = ToolContext(storage=store, workspace=tmp_path / "ws")
    for url in (
        "http://localhost/admin",
        "http://127.0.0.1:8000/",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://printer.local/",
        "file:///etc/passwd",
    ):
        with pytest.raises(ToolError):
            await ensure_public_url(url, context)

    async def resolver(host: str, port: int) -> list[str]:
        return ["10.0.0.5"]

    context.resolver = resolver
    with pytest.raises(ToolError):
        await ensure_public_url("https://rebind.example/", context)

    async def public_resolver(host: str, port: int) -> list[str]:
        return ["93.184.216.34"]

    context.resolver = public_resolver
    assert await ensure_public_url("https://example.com/", context) == "https://example.com/"


def test_extract_html_text() -> None:
    title, text = extract_html_text(
        "<html><head><title>My Page</title><style>.x{}</style></head>"
        "<body><h1>Hello</h1><script>alert(1)</script><p>World &amp; friends</p></body></html>"
    )
    assert title == "My Page"
    assert "Hello" in text and "World & friends" in text
    assert "alert" not in text


async def test_memory_tools_and_knowledge_search(tmp_path: Path) -> None:
    store = SqliteStore(":memory:")
    store.migrate()
    context = ToolContext(storage=store, workspace=tmp_path / "ws")
    registry = build_tool_registry()
    ok, text = await registry.execute(
        "save_memory", {"content": "User is learning Rust", "category": "project"}, context
    )
    assert ok and "Saved to long-term memory" in text
    ok, text = await registry.execute("save_memory", {"content": "User is learning Rust"}, context)
    assert ok and "Already in memory" in text
    ok, text = await registry.execute("list_memories", {}, context)
    assert ok and "learning Rust" in text

    store.create_doc("Rust notes", source="test", chunks=["Ownership prevents data races."])
    ok, text = await registry.execute("knowledge_search", {"query": "ownership data races"}, context)
    assert ok and "Ownership prevents data races" in text
    ok, text = await registry.execute("knowledge_search", {"query": "zzzz unmatched"}, context)
    assert ok and "No matching passages" in text


def test_parse_tool_action_variants() -> None:
    assert parse_tool_action('{"tool": "calculator", "arguments": {"expression": "1+1"}}') == (
        "calculator",
        {"expression": "1+1"},
    )
    fenced = 'I will calculate.\n```json\n{"tool": "web_search", "arguments": {"query": "mars"}}\n```'
    assert parse_tool_action(fenced) == ("web_search", {"query": "mars"})
    assert parse_tool_action('{"tool":"web_search","arguments":"{\\"query\\":\\"venus\\"}"}') == (
        "web_search",
        {"query": "venus"},
    )
    assert parse_tool_action('{"tool": "save_memory", "content": "likes tea"}') == (
        "save_memory",
        {"content": "likes tea"},
    )
    assert parse_tool_action(
        '{"tool_calls": [{"function": {"name": "calculator", "arguments": "{\\"expression\\": \\"2+2\\"}"}}]}'
    ) == ("calculator", {"expression": "2+2"})
    assert parse_tool_action("Just a normal answer about tools.") is None
    assert parse_tool_action('{"tool": "calculator", "arguments": [1, 2]}') is None


# --------------------------------------------------------------------------- agents & memory


def test_builtin_agents_and_custom_crud(tmp_path: Path) -> None:
    client = make_client(tmp_path, ScriptedProvider(["hello"]))
    with client:
        agents = client.get("/api/v1/agents")
        assert agents.status_code == 200
        items = agents.json()
        assert [agent["agent_id"] for agent in items[: len(BUILTIN_AGENTS)]] == [
            agent.agent_id for agent in BUILTIN_AGENTS
        ]
        assert all(agent["builtin"] for agent in items[: len(BUILTIN_AGENTS)])
        assert any(agent["agent_id"] == "researcher" for agent in items)
        assert items[0]["icon"] == "reactor"

        created = client.post(
            "/api/v1/agents",
            json={
                "name": "Rocket Buddy",
                "tagline": "Answers space questions",
                "system_prompt": "You are an aerospace enthusiast.",
                "tools": ["web_search", "calculator", "not_a_tool"],
                "icon": "rocket",
                "accent": "#22d3ee",
                "temperature": 0.5,
            },
        )
        assert created.status_code == 201
        agent = created.json()
        assert agent["agent_id"].startswith("custom-")
        assert agent["tools"] == ["web_search", "calculator"]
        assert agent["builtin"] is False

        updated = client.put(
            f"/api/v1/agents/{agent['agent_id']}",
            json={
                "name": "Rocket Buddy II",
                "tagline": "Still space",
                "system_prompt": "You explain orbits.",
                "tools": ["calculator"],
                "icon": "rocket",
                "accent": "#22d3ee",
                "temperature": None,
            },
        )
        assert updated.status_code == 200
        assert updated.json()["name"] == "Rocket Buddy II"

        assert client.put(
            "/api/v1/agents/jarvis",
            json={
                "name": "Hacked",
                "system_prompt": "x",
                "tools": [],
                "icon": "bot",
                "accent": "#000000",
            },
        ).status_code == 400
        assert client.delete("/api/v1/agents/jarvis").status_code == 400
        assert client.post(
            "/api/v1/agents",
            json={"name": "Bad", "system_prompt": "x", "tools": [], "icon": "unknown-icon"},
        ).status_code == 400
        assert client.delete(f"/api/v1/agents/{agent['agent_id']}").status_code == 204
        assert client.delete(f"/api/v1/agents/{agent['agent_id']}").status_code == 404


def test_memories_api_and_remember_command(tmp_path: Path) -> None:
    provider = ScriptedProvider(["Noted — I'll remember that.", "Sure thing."])
    app = create_app(settings=fast_settings(tmp_path), providers=[provider])
    with TestClient(app) as client:
        added = client.post(
            "/api/v1/memories",
            json={"content": "Loves orbital mechanics", "category": "preference", "pinned": True},
        )
        assert added.status_code == 201
        memory = added.json()
        assert memory["pinned"] is True and memory["category"] == "preference"

        patched = client.patch(
            f"/api/v1/memories/{memory['memory_id']}",
            json={"category": "fact"},
        )
        assert patched.status_code == 200
        assert patched.json()["pinned"] is True and patched.json()["category"] == "fact"

        listed = client.get("/api/v1/memories").json()
        assert listed["total"] == 1
        assert listed["items"][0]["content"] == "Loves orbital mechanics"

        first = client.post(
            "/api/v1/assistant/chat",
            json={"message": "Remember that my favourite editor is Neovim", "stream": False},
        )
        assert first.status_code == 200
        conversation_id = first.json()["conversation_id"]
        assert conversation_id
        memories = client.get("/api/v1/memories").json()["items"]
        assert any("favourite editor is Neovim" in item["content"] for item in memories)
        assert len(memories) == 2

        second = client.post(
            "/api/v1/assistant/chat",
            json={
                "message": "What is my favourite editor?",
                "conversation_id": conversation_id,
                "stream": False,
            },
        )
        assert second.status_code == 200
        system_prompt = provider.requests[-1].messages[0].content
        assert "Neovim" in system_prompt
        assert "Loves orbital mechanics" in system_prompt

        assert client.patch("/api/v1/memories/missing", json={"pinned": True}).status_code == 404
        assert client.delete("/api/v1/memories/missing").status_code == 404
        cleared = client.delete("/api/v1/memories")
        assert cleared.status_code == 200 and cleared.json()["deleted"] == 2
        assert client.get("/api/v1/memories").json()["total"] == 0


# --------------------------------------------------------------------------- assistant


def test_assistant_stream_with_knowledge_citations(tmp_path: Path) -> None:
    provider = ScriptedProvider(["Staging ships with `make ship-staging` [K1]."])
    app = create_app(settings=fast_settings(tmp_path), providers=[provider])
    with TestClient(app) as client:
        doc = client.post(
            "/api/v1/knowledge",
            json={
                "title": "Deploy Runbook",
                "content": "The staging cluster deploys with make ship-staging after tests pass. "
                "Rollback uses make rollback.",
                "source": "handbook.md",
            },
        )
        assert doc.status_code == 201
        assert doc.json()["chunks"] >= 1

        response = client.post(
            "/api/v1/assistant/chat",
            json={
                "message": "How do I deploy staging?",
                "provider_id": "fake",
                "model_id": "fake-1",
            },
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = parse_sse(response.text)
        names = [name for name, _ in events]
        assert names[0] == "run.started"
        assert "message.created" in names
        assert "assistant.started" in names
        assert "assistant.delta" in names
        assert names[-2:] == ["assistant.completed", "done"]

        deltas = "".join(data["delta"] for name, data in events if name == "assistant.delta")
        completed = events[-2][1]
        assert deltas == completed["message"]["content"]
        assert completed["sources"]
        assert completed["sources"][0]["marker"] == "K1"
        assert completed["sources"][0]["title"] == "Deploy Runbook"
        conversation_id = completed["conversation_id"]
        assert completed["title"] == "How do I deploy staging?"

        system_prompt = provider.requests[0].messages[0].content
        assert "Deploy Runbook" in system_prompt
        assert "[K1]" in system_prompt

        session = client.get(f"/api/v1/conversations/{conversation_id}").json()
        assert session["pinned"] is False
        assert session["agent_id"] == "jarvis"
        assert len(session["messages"]) == 2
        assistant_message = session["messages"][1]
        assert assistant_message["metadata"]["sources"][0]["marker"] == "K1"
        assert assistant_message["metadata"]["model_id"] == "fake-1"
        assert session["title"] == "How do I deploy staging?"


def test_assistant_stream_tool_loop_with_auto_approval(tmp_path: Path) -> None:
    action = json.dumps(
        {"tool": "save_memory", "arguments": {"content": "User loves aerospace history"}}
    )
    provider = ScriptedProvider([action, "Saved — I will remember you love aerospace history."])
    app = create_app(settings=fast_settings(tmp_path), providers=[provider])
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/assistant/chat",
            json={
                "message": "Please keep in mind I love aerospace history",
                "approval_mode": "auto",
                "provider_id": "fake",
                "model_id": "fake-1",
            },
        )
        assert response.status_code == 200
        events = parse_sse(response.text)
        names = [name for name, _ in events]
        assert "tool.started" in names and "tool.completed" in names
        assert "assistant.reset" not in names  # the JSON action was held back, never shown
        deltas = "".join(data["delta"] for name, data in events if name == "assistant.delta")
        assert deltas == "Saved — I will remember you love aerospace history."
        completed = events[-2][1]
        assert completed["tool_trace"][0]["tool"] == "save_memory"
        assert completed["tool_trace"][0]["ok"] is True
        assert completed["tool_trace"][0]["status"] == "completed"

        memories = client.get("/api/v1/memories").json()["items"]
        assert any("aerospace history" in item["content"] for item in memories)
        # The tool result was fed back to the model as an internal user message.
        second_request = provider.requests[1]
        assert "TOOL RESULT for save_memory (ok=True)" in second_request.messages[-1].content
        assert any(m.role == "assistant" and '"tool"' in m.content for m in second_request.messages)

        session_id = completed["conversation_id"]
        session = client.get(f"/api/v1/conversations/{session_id}").json()
        metadata = session["messages"][-1]["metadata"]
        assert metadata["tool_trace"][0]["tool"] == "save_memory"
        assert len(session["messages"]) == 2


async def test_assistant_tool_denied_and_approval_remember(tmp_path: Path) -> None:
    store = SqliteStore(":memory:")
    store.migrate()
    action = json.dumps(
        {"tool": "workspace_write", "arguments": {"path": "plan.txt", "content": "secret plan"}}
    )
    provider = ScriptedProvider(
        [
            action,
            "Understood, I won't write that file.",
            action,
            "Written after approval.",
        ]
    )
    from jarvis.providers.registry import ProviderRegistry
    from jarvis.routing import ModelRouter

    registry = ProviderRegistry([provider])
    settings = Settings(
        requests_per_minute=10_000,
        scheduler_enabled=False,
        workspace_dir=str(tmp_path / "ws"),
    )
    tools = build_tool_registry()
    assistant = AssistantService(
        storage=store,
        get_registry=lambda: registry,
        get_router=lambda: ModelRouter(registry, settings),
        settings=settings,
        tools=tools,
        workspace=tmp_path / "ws",
    )

    async def consume_deny() -> list[tuple[str, dict[str, Any]]]:
        events: list[tuple[str, dict[str, Any]]] = []

        async def runner() -> None:
            async for name, data in assistant.stream(
                AssistantRequest(
                    message="Write plan.txt",
                    agent_id="coder",
                    model_id="fake/fake-1",
                    approval_mode="ask",
                )
            ):
                events.append((name, data))
                if name == "tool.approval_required":
                    assert assistant.approvals.resolve(
                        data["approval_id"], "deny", remember=True
                    )

        await asyncio.wait_for(runner(), timeout=10)
        return events

    events = await consume_deny()
    names = [name for name, _ in events]
    assert "tool.approval_required" in names
    assert "tool.approval_resolved" in names
    completed = dict(events)["assistant.completed"]
    assert completed["tool_trace"][0]["status"] == "denied"
    assert completed["message"]["content"] == "Understood, I won't write that file."
    assert not (tmp_path / "ws" / "plan.txt").exists()

    # Second run on the same conversation with remember=True? Remember only applies to allow.
    async def consume_allow() -> None:
        async def runner() -> None:
            async for name, data in assistant.stream(
                AssistantRequest(
                    conversation_id=completed["conversation_id"],
                    message="Write plan.txt now",
                    agent_id="coder",
                    model_id="fake/fake-1",
                    approval_mode="ask",
                )
            ):
                if name == "tool.approval_required":
                    assert assistant.approvals.resolve(
                        data["approval_id"], "allow", remember=True
                    )

        await asyncio.wait_for(runner(), timeout=10)

    await consume_allow()
    assert (tmp_path / "ws" / "plan.txt").read_text(encoding="utf-8") == "secret plan"
    # A third run in the same conversation skips the approval prompt because remember=True.
    provider._replies = [action, "Approved automatically."]
    events_third: list[tuple[str, dict[str, Any]]] = []
    async for name, data in assistant.stream(
        AssistantRequest(
            conversation_id=completed["conversation_id"],
            message="Write plan.txt again",
            agent_id="coder",
            model_id="fake/fake-1",
            approval_mode="ask",
        )
    ):
        events_third.append((name, data))
    assert "tool.approval_required" not in [name for name, _ in events_third]
    assert dict(events_third)["assistant.completed"]["tool_trace"][0]["ok"] is True


def test_assistant_approval_http_endpoint(tmp_path: Path) -> None:
    app = create_app(settings=fast_settings(tmp_path), providers=[ScriptedProvider(["hi"])])
    with TestClient(app) as client:
        assert client.post(
            "/api/v1/approvals/nope", json={"decision": "allow"}
        ).status_code == 404
        pending = app.state.assistant.approvals.request(
            run_id="run-1",
            conversation_id="conv-1",
            tool="run_python",
            arguments={"code": "print(1)"},
            risk="high",
        )
        resolved = client.post(
            f"/api/v1/approvals/{pending.approval_id}",
            json={"decision": "allow", "remember": True},
        )
        assert resolved.status_code == 200
        assert pending.event.is_set()
        assert pending.decision == "allow"
        assert pending.remember is True
        assert client.post(
            f"/api/v1/approvals/{pending.approval_id}", json={"decision": "maybe"}
        ).status_code == 422


def test_assistant_compare_mode_and_conversation_crud(tmp_path: Path) -> None:
    provider = ScriptedProvider(["first answer", "second answer", "main answer"])
    app = create_app(settings=fast_settings(tmp_path), providers=[provider])
    with TestClient(app) as client:
        compare = client.post(
            "/api/v1/assistant/chat",
            json={
                "message": "Compare models",
                "provider_id": "fake",
                "model_id": "fake-1",
                "stream": False,
                "save": False,
            },
        )
        assert compare.status_code == 200
        assert compare.json()["conversation_id"] is None
        assert compare.json()["message"]["content"] == "first answer"
        assert client.get("/api/v1/conversations").json()["total"] == 0

        second = client.post(
            "/api/v1/assistant/chat",
            json={
                "message": "Compare models",
                "provider_id": "fake",
                "model_id": "fake-2",
                "stream": False,
                "save": False,
            },
        )
        assert second.status_code == 200
        assert second.json()["message"]["content"] == "second answer"
        assert client.get("/api/v1/conversations").json()["total"] == 0

        created = client.post(
            "/api/v1/assistant/chat",
            json={"message": "Hello JARVIS", "stream": False},
        )
        assert created.status_code == 200
        session_id = created.json()["conversation_id"]
        assert created.json()["title"] == "Hello JARVIS"

        listed = client.get("/api/v1/conversations").json()
        assert listed["total"] == 1
        summary = listed["items"][0]
        assert summary["pinned"] is False
        assert summary["message_count"] == 2
        assert summary["agent_id"] == "jarvis"

        renamed = client.patch(
            f"/api/v1/conversations/{session_id}",
            json={"title": "Renamed chat", "pinned": True, "agent_id": "researcher"},
        )
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Renamed chat"
        assert renamed.json()["pinned"] is True
        assert renamed.json()["agent_id"] == "researcher"
        assert client.get("/api/v1/conversations").json()["items"][0]["pinned"] is True

        assert client.patch(
            f"/api/v1/conversations/{session_id}", json={"agent_id": "ghost"}
        ).status_code == 404
        assert client.patch(
            f"/api/v1/conversations/{session_id}", json={"title": "   "}
        ).status_code == 400

        built = client.post(
            "/api/v1/conversations",
            json={"title": "Empty chat", "agent_id": "coder", "model_id": "fake/fake-1"},
        )
        assert built.status_code == 201
        assert built.json()["agent_id"] == "coder"
        assert built.json()["model_id"] == "fake/fake-1"
        assert client.delete(f"/api/v1/conversations/{session_id}").status_code == 204
        assert client.get(f"/api/v1/conversations/{session_id}").status_code == 404


def test_assistant_images_validation_and_multimodal_payload(tmp_path: Path) -> None:
    provider = ScriptedProvider(["A small blue square."])
    app = create_app(settings=fast_settings(tmp_path), providers=[provider])
    with TestClient(app) as client:
        rejected = client.post(
            "/api/v1/assistant/chat",
            json={"message": "What is this?", "images": [{"mime_type": "image/png", "data": "x"}]},
        )
        assert rejected.status_code == 422
        empty = client.post("/api/v1/assistant/chat", json={"message": "   "})
        assert empty.status_code == 422
        bad_b64 = client.post(
            "/api/v1/assistant/chat",
            json={
                "message": "What is this?",
                "images": [{"mime_type": "image/png", "data": "!!!!" + "a" * 20}],
                "stream": False,
            },
        )
        assert bad_b64.status_code == 422
        assert bad_b64.json()["error"]["code"] == "invalid_request"

        ok = client.post(
            "/api/v1/assistant/chat",
            json={
                "message": "What is this?",
                "images": [{"mime_type": "image/png", "data": PNG_B64}],
                "stream": False,
            },
        )
        assert ok.status_code == 200
        assert ok.json()["message"]["content"] == "A small blue square."
        request = provider.requests[-1]
        assert request.messages[-1].images
        assert request.messages[-1].images[0].mime_type == "image/png"
        session = client.get(
            f"/api/v1/conversations/{ok.json()['conversation_id']}"
        ).json()
        assert session["messages"][0]["metadata"]["images"][0]["data"] == PNG_B64


def test_assistant_error_paths(tmp_path: Path) -> None:
    provider = ScriptedProvider(["unused"])
    app = create_app(settings=fast_settings(tmp_path), providers=[provider])
    with TestClient(app) as client:
        unknown_model = client.post(
            "/api/v1/assistant/chat",
            json={"message": "hi", "model_id": "ghost/model-9", "stream": False},
        )
        assert unknown_model.status_code == 400
        assert unknown_model.json()["error"]["code"] == "invalid_request"

        unknown_agent = client.post(
            "/api/v1/assistant/chat",
            json={"message": "hi", "agent_id": "ghost", "stream": False},
        )
        assert unknown_agent.status_code == 404
        assert unknown_agent.json()["error"]["code"] == "not_found"

        streaming_failure = client.post(
            "/api/v1/assistant/chat",
            json={"message": "hi", "model_id": "ghost/model-9"},
        )
        events = parse_sse(streaming_failure.text)
        assert events[0][0] == "assistant.failed"
        assert events[0][1]["error"]["code"] == "invalid_request"
        assert events[-1][0] == "done"

        unknown_conversation = client.post(
            "/api/v1/assistant/chat",
            json={"message": "hi", "conversation_id": "missing", "stream": False},
        )
        assert unknown_conversation.status_code == 404

        assert client.post("/api/v1/assistant/cancel/none", json={}).json()["cancelled"] is False

    failing = FakeProvider(
        error="upstream body with sk-secret-token", error_code="timed_out"
    )
    app2 = create_app(settings=fast_settings(tmp_path / "second"), providers=[failing])
    with TestClient(app2) as client:
        failed = client.post(
            "/api/v1/assistant/chat",
            json={"message": "hi", "stream": False},
        )
        assert failed.status_code == 504
        body = failed.json()
        assert body["error"]["code"] == "timed_out"
        assert "sk-secret-token" not in json.dumps(body)

    app3 = create_app(settings=fast_settings(tmp_path / "third", providers_file=str(tmp_path / "none.json")))
    with TestClient(app3) as client:
        none = client.post("/api/v1/assistant/chat", json={"message": "hi", "stream": False})
        assert none.status_code == 503
        assert none.json()["error"]["code"] == "provider_unavailable"


def test_cancel_active_assistant_run(tmp_path: Path) -> None:
    async def scenario() -> None:
        class SlowProvider(ScriptedProvider):
            async def stream_chat(self, request: ChatRequest) -> AsyncIterator[ChatStreamEvent]:
                self.requests.append(request)
                yield ChatStreamEvent(delta="Starting")
                await asyncio.sleep(0.05)
                yield ChatStreamEvent(delta=" never")

        store = SqliteStore(":memory:")
        store.migrate()
        provider = SlowProvider(["unused"])
        from jarvis.providers.registry import ProviderRegistry
        from jarvis.routing import ModelRouter

        registry = ProviderRegistry([provider])
        settings = Settings(requests_per_minute=10_000, scheduler_enabled=False)
        assistant = AssistantService(
            storage=store,
            get_registry=lambda: registry,
            get_router=lambda: ModelRouter(registry, settings),
            settings=settings,
            tools=build_tool_registry(),
            workspace=tmp_path / "ws",
        )
        events: list[tuple[str, dict[str, Any]]] = []
        run_id = ""

        async def consume() -> None:
            nonlocal run_id
            async for name, data in assistant.stream(AssistantRequest(message="go slow")):
                events.append((name, data))
                if name == "run.started":
                    run_id = str(data["run_id"])
                if name == "assistant.delta":
                    assert assistant.cancel_run(run_id) is True

        await asyncio.wait_for(consume(), timeout=3)
        names = [name for name, _ in events]
        assert "assistant.cancelled" in names
        assert names[-1] == "done"
        cancelled = dict(events)["assistant.cancelled"]
        assert cancelled["partial"] == "Starting"
        assert assistant.cancel_run("unknown") is False

    asyncio.run(scenario())


# --------------------------------------------------------------------------- knowledge API


def test_knowledge_api_validation_and_deletion(tmp_path: Path) -> None:
    client = make_client(tmp_path, ScriptedProvider(["hi"]))
    with client:
        html = client.post(
            "/api/v1/knowledge",
            json={
                "title": "HTML page",
                "content": "<html><head><title>Doc</title></head><body><p>Hello knowledge</p>"
                "<script>evil()</script></body></html>",
                "format": "html",
                "source": "uploaded.html",
            },
        )
        assert html.status_code == 201
        doc = html.json()
        assert doc["chunks"] == 1
        assert doc["mime"] == "text/html"

        listed = client.get("/api/v1/knowledge").json()
        assert listed["total"] == 1
        assert listed["chunks"] == 1

        assert client.post(
            "/api/v1/knowledge", json={"title": "Empty", "content": "   ", "format": "text"}
        ).status_code == 400
        assert client.delete(f"/api/v1/knowledge/{doc['doc_id']}").status_code == 204
        assert client.delete(f"/api/v1/knowledge/{doc['doc_id']}").status_code == 404
        assert client.get("/api/v1/knowledge").json()["total"] == 0


# --------------------------------------------------------------------------- automations


def test_schedule_validation_and_next_run() -> None:
    from datetime import UTC, datetime, timedelta

    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    upcoming = (now + timedelta(hours=2)).isoformat()
    once = validate_schedule(schedule_type="once", schedule_at=upcoming, now=now)
    assert once["next_run_at"] == upcoming
    with pytest.raises(ScheduleError):
        validate_schedule(
            schedule_type="once", schedule_at=(now - timedelta(minutes=1)).isoformat(), now=now
        )
    with pytest.raises(ScheduleError):
        validate_schedule(schedule_type="once", now=now)
    with pytest.raises(ScheduleError):
        validate_schedule(schedule_type="interval", every_minutes=0, now=now)
    with pytest.raises(ScheduleError):
        validate_schedule(schedule_type="daily", time_of_day="25:99", now=now)
    with pytest.raises(ScheduleError):
        validate_schedule(schedule_type="weekly", now=now)

    interval = validate_schedule(schedule_type="interval", every_minutes=30, now=now)
    assert interval["next_run_at"] == (now + timedelta(minutes=30)).isoformat()
    daily = validate_schedule(schedule_type="daily", time_of_day="9:05", now=now)
    assert daily["time_of_day"] == "09:05"
    assert daily["next_run_at"]

    assert compute_next_run(
        schedule_type="once",
        schedule_at=upcoming,
        every_minutes=None,
        time_of_day=None,
        after=now + timedelta(hours=3),
    ) is None
    assert compute_next_run(
        schedule_type="interval",
        schedule_at=None,
        every_minutes=15,
        time_of_day=None,
        after=now,
    ) == (now + timedelta(minutes=15)).isoformat()


def test_automations_api_manual_run_and_scheduler_tick(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    provider = ScriptedProvider(["Morning briefing: all systems nominal.", "Scheduled run output."])
    app = create_app(settings=fast_settings(tmp_path), providers=[provider])
    with TestClient(app) as client:
        invalid = client.post(
            "/api/v1/tasks",
            json={
                "title": "Bad",
                "prompt": "x",
                "schedule_type": "daily",
                "time_of_day": "99:99",
            },
        )
        assert invalid.status_code == 400
        past = client.post(
            "/api/v1/tasks",
            json={
                "title": "Past",
                "prompt": "x",
                "schedule_type": "once",
                "schedule_at": (datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
            },
        )
        assert past.status_code == 400

        created = client.post(
            "/api/v1/tasks",
            json={
                "title": "Morning briefing",
                "prompt": "Give me a short morning briefing.",
                "agent_id": "researcher",
                "schedule_type": "interval",
                "every_minutes": 60,
            },
        )
        assert created.status_code == 201
        task = created.json()
        assert task["enabled"] is True
        assert task["next_run_at"]

        listed = client.get("/api/v1/tasks").json()
        assert listed["total"] == 1

        updated = client.patch(
            f"/api/v1/tasks/{task['task_id']}",
            json={"title": "Daily briefing", "every_minutes": 30, "agent_id": "jarvis"},
        )
        assert updated.status_code == 200
        assert updated.json()["title"] == "Daily briefing"
        assert updated.json()["every_minutes"] == 30

        disabled = client.patch(
            f"/api/v1/tasks/{task['task_id']}", json={"enabled": False}
        )
        assert disabled.status_code == 200 and disabled.json()["enabled"] is False

        run = client.post(f"/api/v1/tasks/{task['task_id']}/run")
        assert run.status_code == 200
        payload = run.json()
        assert payload["status"] == "ok"
        assert "Morning briefing: all systems nominal." in payload["result"]
        assert payload["task"]["run_count"] == 1
        assert payload["task"]["last_status"] == "ok"
        assert payload["conversation_id"]
        session = client.get(f"/api/v1/conversations/{payload['conversation_id']}").json()
        assert session["title"].startswith("⚡")
        assert session["messages"][-1]["content"].startswith("Morning briefing")
        assert payload["task"]["next_run_at"] is not None
        assert provider.requests[-1].messages[-1].content.startswith("Give me a short morning")

        # A due one-shot task inserted directly is picked up by the scheduler tick.
        due_at = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
        due = app.state.storage.add_task(
            title="Due task",
            prompt="Run now please",
            agent_id="jarvis",
            model_id=None,
            schedule_type="once",
            schedule_at=due_at,
            every_minutes=None,
            time_of_day=None,
            next_run_at=due_at,
            enabled=True,
        )
        results = asyncio.run(app.state.scheduler.tick())
        assert len(results) == 1
        assert results[0]["status"] == "ok"
        assert results[0]["result"] == "Scheduled run output."
        finished = app.state.storage.get_task(due["task_id"])
        assert finished is not None and finished["next_run_at"] is None
        assert finished["run_count"] == 1

        token = client.patch(
            f"/api/v1/tasks/{task['task_id']}", json={"enabled": True}
        )
        assert token.status_code == 200 and token.json()["enabled"] is True
        assert client.post("/api/v1/tasks/nope/run").status_code == 404
        assert client.patch("/api/v1/tasks/nope", json={"title": "x"}).status_code == 404
        assert client.delete("/api/v1/tasks/nope").status_code == 404
        assert client.delete(f"/api/v1/tasks/{task['task_id']}").status_code == 204
        assert client.delete(f"/api/v1/tasks/{due['task_id']}").status_code == 204


async def test_scheduler_records_provider_failure(tmp_path: Path) -> None:
    store = SqliteStore(":memory:")
    store.migrate()
    provider = FakeProvider(error="raw secret upstream", error_code="provider_unavailable")
    from jarvis.providers.registry import ProviderRegistry
    from jarvis.routing import ModelRouter

    registry = ProviderRegistry([provider])
    settings = Settings(requests_per_minute=10_000, scheduler_enabled=False)
    assistant = AssistantService(
        storage=store,
        get_registry=lambda: registry,
        get_router=lambda: ModelRouter(registry, settings),
        settings=settings,
        tools=build_tool_registry(),
        workspace=tmp_path / "ws",
    )
    scheduler = TaskScheduler(storage=store, assistant=assistant, enabled=False)
    now = datetime_now_iso()
    task = store.add_task(
        title="Will fail",
        prompt="anything",
        agent_id="jarvis",
        model_id=None,
        schedule_type="interval",
        schedule_at=None,
        every_minutes=10,
        time_of_day=None,
        next_run_at=now,
        enabled=True,
    )
    result = await scheduler.run_task(task)
    assert result["status"] == "error"
    assert "raw secret" not in result["result"]
    stored = store.get_task(task["task_id"])
    assert stored is not None
    assert stored["last_status"] == "error"
    assert "raw secret" not in (stored["last_result"] or "")


def datetime_now_iso() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()


# --------------------------------------------------------------------------- export/stats


def test_export_stats_tools_probe_and_auth(tmp_path: Path) -> None:
    provider = ScriptedProvider(["Answer for export.", "OK"])
    token = "secret-token-" + "x" * 24
    app = create_app(
        settings=fast_settings(tmp_path, client_token=token),
        providers=[provider],
    )
    headers = {"authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        assert client.get("/api/v1/stats").status_code == 401
        chat = client.post(
            "/api/v1/assistant/chat",
            headers=headers,
            json={"message": "Export me", "stream": False},
        )
        assert chat.status_code == 200
        conversation_id = chat.json()["conversation_id"]
        client.post(
            "/api/v1/memories",
            headers=headers,
            json={"content": "User exports backups", "category": "note"},
        )
        client.post(
            "/api/v1/knowledge",
            headers=headers,
            json={"title": "Notes", "content": "Backups are useful.", "format": "text"},
        )

        markdown = client.get(
            "/api/v1/export", params={"conversation_id": conversation_id}, headers=headers
        )
        assert markdown.status_code == 200
        assert "attachment" in markdown.headers["content-disposition"]
        assert "Answer for export." in markdown.text
        assert "## User" in markdown.text and "## JARVIS" in markdown.text

        full_json = client.get(
            "/api/v1/export", params={"format": "json"}, headers=headers
        )
        assert full_json.status_code == 200
        backup = full_json.json()
        assert backup["app"] == "JARVIS"
        assert len(backup["conversations"]) == 1
        assert backup["memories"][0]["content"] == "User exports backups"
        assert backup["documents"][0]["title"] == "Notes"

        full_markdown = client.get(
            "/api/v1/export", params={"format": "markdown"}, headers=headers
        )
        assert "## Memory vault" in full_markdown.text
        assert "## Knowledge base" in full_markdown.text

        assert client.get(
            "/api/v1/export", params={"conversation_id": "missing"}, headers=headers
        ).status_code == 404

        stats = client.get("/api/v1/stats", headers=headers).json()
        assert stats["stats"]["conversations"] == 1
        assert stats["stats"]["messages"] == 2
        assert stats["stats"]["memories"] == 1
        assert stats["stats"]["documents"] == 1
        assert stats["providers"] == 1
        assert stats["models"] == 2
        assert stats["agents"] == len(BUILTIN_AGENTS)
        assert stats["scheduler"]["enabled"] is False
        assert stats["scheduler"]["running"] is False

        tools = client.get("/api/v1/tools", headers=headers).json()
        assert len(tools) >= 11
        assert {"name", "description", "parameters", "risk"} <= set(tools[0])

        probe = client.post(
            "/api/v1/probe",
            headers=headers,
            json={"provider_id": "fake", "model_id": "fake-1"},
        )
        assert probe.status_code == 200
        assert probe.json()["ok"] is True
        assert probe.json()["reply"] == "OK"

        assert client.post(
            "/api/v1/probe",
            headers=headers,
            json={"provider_id": "ghost", "model_id": "fake-1"},
        ).status_code == 404
        assert client.post(
            "/api/v1/probe",
            headers=headers,
            json={"provider_id": "fake", "model_id": "ghost"},
        ).status_code == 404


def test_probe_reports_provider_error_safely(tmp_path: Path) -> None:
    failing = FakeProvider(error="raw secret upstream", error_code="provider_unavailable")
    probe_token = "probe-token-" + "y" * 24
    app = create_app(
        settings=fast_settings(tmp_path, client_token=probe_token),
        providers=[failing],
    )
    headers = {"authorization": f"Bearer {probe_token}"}
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/probe",
            headers=headers,
            json={"provider_id": "fake", "model_id": "fake-1"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["ok"] is False
        assert body["error"] == "provider_unavailable"
        assert "raw secret" not in json.dumps(body)


# --------------------------------------------------------------------------- storage edge cases


def test_message_metadata_roundtrip_and_agent_lookup(tmp_path: Path) -> None:
    store = SqliteStore(":memory:")
    store.migrate()
    session = store.create_session("Meta", agent_id="researcher", model_id="fake/fake-1")
    store.add_message(session, "user", "hello", metadata={"images": [], "agent_id": "researcher"})
    store.add_message(session, "assistant", "hi", metadata={"sources": [{"marker": "K1"}], "tool_trace": []})
    loaded = store.get_session(session)
    assert loaded is not None
    assert loaded["agent_id"] == "researcher"
    assert loaded["pinned"] == 0
    assert loaded["messages"][0]["metadata"]["agent_id"] == "researcher"
    assert loaded["messages"][1]["metadata"]["sources"][0]["marker"] == "K1"
    store.update_session(session, pinned=True, title="Renamed")
    loaded = store.get_session(session)
    assert loaded is not None and loaded["pinned"] == 1 and loaded["title"] == "Renamed"
    detailed, total = store.list_sessions_detailed(10, 0)
    assert total == 1 and detailed[0]["pinned"] == 1 and detailed[0]["message_count"] == 2

    assert get_agent(store, "jarvis") is not None
    assert get_agent(store, "missing") is None
    assert len(list_agents(store)) == len(BUILTIN_AGENTS)
    with sqlite3.connect(":memory:") as connection:
        assert connection.execute("SELECT 1").fetchone() == (1,)


# --------------------------------------------------------------------------- workspace artifacts


def test_workspace_artifacts_api(tmp_path: Path) -> None:
    token = "artifact-token-" + "z" * 24
    app = create_app(
        settings=fast_settings(tmp_path, client_token=token),
        providers=[ScriptedProvider(["ok"])],
    )
    headers = {"authorization": f"Bearer {token}"}
    root = Path(app.state.workspace)
    (root / "reports").mkdir(parents=True, exist_ok=True)
    (root / "reports" / "brief.md").write_text("# Brief\n\nHello artifacts.", encoding="utf-8")
    (root / "script.py").write_text("print('hi')\n", encoding="utf-8")
    (root / "blob.bin").write_bytes(b"\x00\x01\x02binary")

    with TestClient(app) as client:
        assert client.get("/api/v1/workspace").status_code == 401
        listing = client.get("/api/v1/workspace", headers=headers)
        assert listing.status_code == 200
        body = listing.json()
        assert body["total"] == 3
        by_path = {item["path"]: item for item in body["items"]}
        assert by_path["reports/brief.md"]["kind"] == "md"
        assert by_path["reports/brief.md"]["name"] == "brief.md"
        assert by_path["script.py"]["kind"] == "code"
        assert by_path["blob.bin"]["kind"] == "text"
        assert by_path["reports/brief.md"]["size"] > 0

        preview = client.get(
            "/api/v1/workspace/file", params={"path": "reports/brief.md"}, headers=headers
        )
        assert preview.status_code == 200
        document = preview.json()
        assert document["content"].startswith("# Brief")
        assert document["binary"] is False
        assert document["truncated"] is False

        binary = client.get(
            "/api/v1/workspace/file", params={"path": "blob.bin"}, headers=headers
        )
        assert binary.status_code == 200
        assert binary.json()["binary"] is True
        assert binary.json()["content"] == ""

        for bad in ("../escape.txt", "..\\escape.txt", "/etc/passwd", "C:/Windows/win.ini", ""):
            denied = client.get(
                "/api/v1/workspace/file", params={"path": bad}, headers=headers
            )
            assert denied.status_code in {400, 404}, bad
        missing = client.get(
            "/api/v1/workspace/file", params={"path": "nope.md"}, headers=headers
        )
        assert missing.status_code == 404

        deleted = client.delete(
            "/api/v1/workspace/file", params={"path": "script.py"}, headers=headers
        )
        assert deleted.status_code == 204
        assert not (root / "script.py").exists()
        assert client.delete(
            "/api/v1/workspace/file", params={"path": "script.py"}, headers=headers
        ).status_code == 404
        assert (root / "reports" / "brief.md").exists()
