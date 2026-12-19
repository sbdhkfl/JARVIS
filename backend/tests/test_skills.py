from __future__ import annotations

import json
import sys
from pathlib import Path

from jarvis.desktop.memory import MemoryStore
from jarvis.desktop.skills import (
    McpClient,
    McpStore,
    SkillManager,
    parse_tool_call,
)


def _write_fake_mcp_server(path: Path) -> Path:
    script = path / "fake_mcp.py"
    script.write_text(
        "import json\n"
        "import sys\n"
        "for line in sys.stdin:\n"
        "    if not line.strip():\n"
        "        continue\n"
        "    msg = json.loads(line)\n"
        "    method = msg.get('method')\n"
        "    msg_id = msg.get('id')\n"
        "    if method == 'initialize':\n"
        "        result = {'protocolVersion': '2024-11-05', 'serverInfo': {'name': 'demo'}}\n"
        "    elif method == 'notifications/initialized':\n"
        "        continue\n"
        "    elif method == 'tools/list':\n"
        "        result = {'tools': [{'name': 'echo', 'description': 'Echo text', "
        "'inputSchema': {'type': 'object'}}]}\n"
        "    elif method == 'tools/call':\n"
        "        args = msg.get('params', {}).get('arguments', {})\n"
        "        result = {'content': [{'type': 'text', 'text': 'echo: ' + str(args.get('text', ''))}]}\n"
        "    else:\n"
        "        result = None\n"
        "    if msg_id is not None:\n"
        "        sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': msg_id, "
        "'result': result}) + '\\n')\n"
        "        sys.stdout.flush()\n",
        encoding="utf-8",
    )
    return script


def test_parse_tool_call_handles_json_and_code_fence() -> None:
    assert parse_tool_call('{"tool": "desktop.list_windows", "arguments": {}}') == {
        "tool": "desktop.list_windows",
        "arguments": {},
    }
    fenced = '```json\n{"tool": "desktop.open_url", "arguments": {"url": "https://example.com"}}\n```'
    assert parse_tool_call(fenced) == {
        "tool": "desktop.open_url",
        "arguments": {"url": "https://example.com"},
    }
    assert parse_tool_call("plain answer") is None
    assert parse_tool_call('{"tool": "x", "arguments": "bad"}') is None


def test_skill_manager_lists_builtins_and_requires_approval(tmp_path: Path) -> None:
    approvals: list[tuple[str, dict]] = []

    def approve(name: str, description: str, arguments: dict) -> bool:
        approvals.append((name, arguments))
        return False

    manager = SkillManager(
        approval_callback=approve,
        memory_store=MemoryStore(tmp_path / "memories.json"),
        mcp_path=tmp_path / "mcp.json",
    )
    tools = manager.list_tools()
    names = {tool["name"] for tool in tools}
    assert "desktop.open_url" in names
    assert "desktop.type_text" in names
    assert manager.has_tool("desktop.open_app")
    assert "desktop." in manager.tool_prompt()
    denied = manager.execute("desktop.open_url", {"url": "https://example.com"})
    assert "Permission denied" in denied
    assert approvals == [("desktop.open_url", {"url": "https://example.com"})]


def test_skill_manager_rejects_unsafe_url_and_non_allowlisted_app(
    tmp_path: Path, monkeypatch
) -> None:
    manager = SkillManager(
        approval_callback=lambda name, desc, args: True,
        memory_store=MemoryStore(tmp_path / "memories.json"),
        mcp_path=tmp_path / "mcp.json",
    )
    assert "only http(s)" in manager.execute("desktop.open_url", {"url": "file:///C:/Windows"})
    assert "not allow-listed" in manager.execute("desktop.open_app", {"app": "cmd"})
    opened: list[str] = []
    monkeypatch.setattr(
        "jarvis.desktop.skills.webbrowser.open", lambda url: opened.append(url) or True
    )
    monkeypatch.setattr("os.startfile", lambda target: opened.append(target), raising=False)
    assert "Opened" in manager.execute("desktop.open_url", {"url": "https://example.com"})
    assert "Opened" in manager.execute("desktop.open_app", {"app": "notepad"})
    assert opened == ["https://example.com", "notepad.exe"]
    assert "Saved to memory" in manager.execute("memory.add", {"text": "prefers dark mode"})
    assert MemoryStore(tmp_path / "memories.json").load()[0]["text"] == "prefers dark mode"


def test_skill_manager_rejects_unknown_and_bad_key(tmp_path: Path) -> None:
    manager = SkillManager(
        approval_callback=lambda name, desc, args: True,
        memory_store=MemoryStore(tmp_path / "memories.json"),
        mcp_path=tmp_path / "mcp.json",
    )
    assert "unknown skill" in manager.execute("shell.exec", {"cmd": "whoami"})
    assert "not allowed" in manager.execute("desktop.press_keys", {"keys": "f12"})


def test_mcp_client_stdio_round_trip(tmp_path: Path) -> None:
    script = _write_fake_mcp_server(tmp_path)
    client = McpClient("demo", sys.executable, [str(script)])
    try:
        tools = client.list_tools()
        assert tools == [
            {
                "name": "echo",
                "description": "Echo text",
                "input_schema": {"type": "object"},
            }
        ]
        assert client.call_tool("echo", {"text": "hello"}) == "echo: hello"
    finally:
        client.close()


def test_skill_manager_refresh_mcp_discovers_and_executes(tmp_path: Path) -> None:
    script = _write_fake_mcp_server(tmp_path)
    store = McpStore(tmp_path / "mcp.json")
    store.save(
        [
            {
                "name": "demo",
                "command": sys.executable,
                "args": [str(script)],
                "env": {},
                "enabled": True,
            }
        ]
    )
    manager = SkillManager(
        approval_callback=lambda name, desc, args: True,
        memory_store=MemoryStore(tmp_path / "memories.json"),
        mcp_path=tmp_path / "mcp.json",
    )
    try:
        tools = manager.refresh_mcp()
        names = {tool["name"] for tool in tools}
        assert "mcp.demo.echo" in names
        assert manager.errors == []
        assert manager.execute("mcp.demo.echo", {"text": "from mcp"}) == "echo: from mcp"
    finally:
        manager.close()


def test_skill_manager_records_bad_mcp_server_error(tmp_path: Path) -> None:
    store = McpStore(tmp_path / "mcp.json")
    store.save(
        [
            {
                "name": "broken",
                "command": str(tmp_path / "does-not-exist.exe"),
                "args": [],
                "env": {},
                "enabled": True,
            }
        ]
    )
    manager = SkillManager(
        approval_callback=lambda name, desc, args: True,
        memory_store=MemoryStore(tmp_path / "memories.json"),
        mcp_path=tmp_path / "mcp.json",
    )
    tools = manager.refresh_mcp()
    assert all(tool["name"] != "mcp.broken.echo" for tool in tools)
    assert len(manager.errors) == 1
    assert "broken" in manager.errors[0]


def test_mcp_store_round_trips_and_skips_invalid(tmp_path: Path) -> None:
    path = tmp_path / "mcp.json"
    path.write_text(
        json.dumps(
            [
                {"name": "ok", "command": "python", "args": ["x"], "env": {"A": "1"}},
                {"name": "", "command": "ignored"},
                "not-a-dict",
            ]
        ),
        encoding="utf-8",
    )
    servers = McpStore(path).load()
    assert len(servers) == 1
    assert servers[0]["name"] == "ok"
    assert servers[0]["enabled"] is True
    McpStore(path).save(servers)
    assert McpStore(path).load() == servers
