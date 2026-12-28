"""Skills: built-in permission-gated desktop tools plus MCP stdio clients.

Every external action requires explicit user approval through the UI callback. No arbitrary
shell execution is offered; desktop app launching is allow-listed and URLs must be http(s).
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ..config import writable_state_dir
from .memory import MemoryStore

ApprovalCallback = Callable[[str, str, dict[str, Any]], bool]

BUILTIN_TOOLS: dict[str, dict[str, Any]] = {
    "desktop.list_windows": {
        "description": "List visible desktop window titles.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    "desktop.focus_window": {
        "description": "Bring a visible window whose title contains the given text to the front.",
        "parameters": {
            "type": "object",
            "properties": {"title": {"type": "string"}},
            "required": ["title"],
        },
    },
    "desktop.open_app": {
        "description": (
            "Open an allow-listed Windows app: notepad, calculator, paint, explorer, settings, "
            "task manager, control panel."
        ),
        "parameters": {
            "type": "object",
            "properties": {"app": {"type": "string"}},
            "required": ["app"],
        },
    },
    "desktop.open_url": {
        "description": "Open an http(s) URL in the default browser.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
        },
    },
    "desktop.type_text": {
        "description": "Type text into the previously focused window via the clipboard.",
        "parameters": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
    "desktop.press_keys": {
        "description": (
            "Press an allow-listed key or shortcut in the focused window, for example enter, esc, "
            "tab, ctrl+c, ctrl+v, ctrl+a, ctrl+s, alt+tab."
        ),
        "parameters": {
            "type": "object",
            "properties": {"keys": {"type": "string"}},
            "required": ["keys"],
        },
    },
    "desktop.read_clipboard": {
        "description": "Read the current clipboard text.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    "desktop.write_clipboard": {
        "description": "Write text to the clipboard.",
        "parameters": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
    "memory.add": {
        "description": "Save a fact or preference to the local Memory Vault.",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "category": {"type": "string"},
            },
            "required": ["text"],
        },
    },
    "voice.speak": {
        "description": "Speak text aloud using the Windows desktop voice.",
        "parameters": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
}

_APP_ALLOWLIST = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "settings": "ms-settings:",
    "task manager": "taskmgr.exe",
    "control panel": "control.exe",
}

_VK = {
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "win": 0x5B,
}
_MODIFIERS = {"ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10}
_ALLOWED_KEYS = set(_VK) | set(_MODIFIERS) | set("abcdefghijklmnopqrstuvwxyz0123456789")


def parse_tool_call(content: str) -> dict[str, Any] | None:
    """Return {tool, arguments} if the model replied with a skill-call JSON object."""
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip() == "```":
            text = "\n".join(lines[1:-1]).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    tool = parsed.get("tool")
    if not isinstance(tool, str) or not tool.strip():
        return None
    arguments = parsed.get("arguments")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return None
    return {"tool": tool.strip(), "arguments": arguments}


def _windows_only(name: str) -> str:
    """Error text for skills that need the Windows user32/clipboard APIs."""
    return f"ERROR: {name} is only available on Windows."


def _safe_server_prefix(name: str) -> str:
    safe = "".join(c if c.isalnum() or c == "_" else "_" for c in name)
    return safe or "server"


class McpError(RuntimeError):
    pass


class McpStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (writable_state_dir() / "mcp.json")

    def load(self) -> list[dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(raw, list):
            return []
        servers: list[dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            command = str(item.get("command") or "").strip()
            if not name or not command:
                continue
            args = item.get("args") or []
            env = item.get("env") or {}
            servers.append(
                {
                    "name": name[:80],
                    "command": command[:500],
                    "args": [str(a) for a in args[:40]] if isinstance(args, list) else [],
                    "env": {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {},
                    "enabled": bool(item.get("enabled", True)),
                }
            )
        return servers

    def save(self, servers: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(servers, indent=2), encoding="utf-8")
        temp.replace(self.path)


class McpClient:
    """Minimal MCP JSON-RPC client over stdio (newline-delimited JSON)."""

    def __init__(
        self,
        name: str,
        command: str,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        self.name = name
        self.command = command
        self.args = list(args or [])
        self.env = dict(env or {})
        self.process: subprocess.Popen[str] | None = None
        self._next_id = 0
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._pending: dict[int, tuple[threading.Event, dict[str, Any]]] = {}
        self._stderr_tail: list[str] = []
        self._initialized = False

    def start(self) -> None:
        if self.process is not None and self.process.poll() is None:
            return
        env = os.environ.copy()
        env.update(self.env)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        try:
            self.process = subprocess.Popen(
                [self.command, *self.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=flags,
            )
        except OSError as exc:
            raise McpError(f"MCP server {self.name!r} could not start: {exc.strerror or exc}") from None
        threading.Thread(target=self._read_stdout, name=f"mcp-{self.name}-out", daemon=True).start()
        threading.Thread(target=self._read_stderr, name=f"mcp-{self.name}-err", daemon=True).start()
        if not self._initialized:
            result = self._request(
                "initialize",
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "JARVIS", "version": "2.0.0"},
                },
                timeout=20.0,
            )
            if not isinstance(result, dict):
                raise McpError(f"MCP server {self.name!r} returned an invalid initialize response")
            self._notify("notifications/initialized", {})
            self._initialized = True

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": params})

    def _write(self, message: dict[str, Any]) -> None:
        process = self.process
        if process is None or process.stdin is None:
            raise McpError(f"MCP server {self.name!r} is not running")
        try:
            with self._write_lock:
                process.stdin.write(json.dumps(message) + "\n")
                process.stdin.flush()
        except (OSError, ValueError) as exc:
            raise McpError(f"MCP server {self.name!r} connection failed: {exc}") from None

    def _read_stdout(self) -> None:
        process = self.process
        if process is None or process.stdout is None:
            return
        for line in process.stdout:
            raw = line.strip()
            if not raw:
                continue
            try:
                message = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            message_id = message.get("id")
            if not isinstance(message_id, int):
                continue
            with self._lock:
                pending = self._pending.get(message_id)
            if pending is not None:
                event, box = pending
                box["response"] = message
                event.set()
        with self._lock:
            pending_items = list(self._pending.values())
        for event, box in pending_items:
            box["eof"] = True
            event.set()

    def _read_stderr(self) -> None:
        process = self.process
        if process is None or process.stderr is None:
            return
        for line in process.stderr:
            text = line.strip()
            if text:
                self._stderr_tail.append(text[:300])
                if len(self._stderr_tail) > 20:
                    self._stderr_tail.pop(0)

    def _request(
        self, method: str, params: dict[str, Any], *, timeout: float = 30.0
    ) -> Any:
        with self._lock:
            self._next_id += 1
            request_id = self._next_id
            event = threading.Event()
            box: dict[str, Any] = {}
            self._pending[request_id] = (event, box)
        try:
            self._write(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": method,
                    "params": params,
                }
            )
            if not event.wait(timeout):
                raise McpError(f"MCP server {self.name!r} timed out on {method}")
        finally:
            with self._lock:
                self._pending.pop(request_id, None)
        if "response" not in box:
            detail = self._stderr_tail[-1] if self._stderr_tail else "connection closed"
            raise McpError(f"MCP server {self.name!r} stopped: {detail}")
        response = box["response"]
        if "error" in response:
            error = response.get("error")
            message = error.get("message") if isinstance(error, dict) else str(error)
            raise McpError(f"MCP server {self.name!r}: {message}")
        return response.get("result")

    def list_tools(self) -> list[dict[str, Any]]:
        self.start()
        result = self._request("tools/list", {})
        if not isinstance(result, dict):
            return []
        tools = result.get("tools")
        if not isinstance(tools, list):
            return []
        normalized: list[dict[str, Any]] = []
        for tool in tools:
            if not isinstance(tool, dict) or not isinstance(tool.get("name"), str):
                continue
            schema = tool.get("inputSchema")
            normalized.append(
                {
                    "name": tool["name"],
                    "description": str(tool.get("description") or ""),
                    "input_schema": schema if isinstance(schema, dict) else {},
                }
            )
        return normalized

    def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        self.start()
        result = self._request(
            "tools/call",
            {"name": name, "arguments": arguments},
            timeout=90.0,
        )
        if not isinstance(result, dict):
            return json.dumps(result, ensure_ascii=False)
        content = result.get("content")
        texts: list[str] = []
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    text = item.get("text")
                    if isinstance(text, str):
                        texts.append(text)
        text = "\n".join(texts).strip()
        if not text:
            text = json.dumps(result, ensure_ascii=False)
        if result.get("isError"):
            return "ERROR: " + text
        return text

    def close(self) -> None:
        process = self.process
        self.process = None
        self._initialized = False
        if process is None:
            return
        try:
            if process.stdin is not None:
                process.stdin.close()
        except OSError:
            pass
        try:
            process.terminate()
            process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            try:
                process.kill()
            except OSError:
                pass


def _user32() -> Any:
    # `ctypes.windll` only exists on Windows; resolve it dynamically so the module
    # imports (and type-checks) cleanly on Linux/macOS.
    user32 = getattr(getattr(ctypes, "windll", None), "user32", None)
    if user32 is None:
        raise RuntimeError("Windows user32 API is not available on this platform")
    return user32


def _enum_windows() -> list[tuple[int, str]]:
    windows: list[tuple[int, str]] = []
    user32 = _user32()
    winfunctype = getattr(ctypes, "WINFUNCTYPE", None)
    if winfunctype is None:
        raise RuntimeError("Windows ctypes callbacks are not available on this platform")

    @winfunctype(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def callback(hwnd: int, lparam: int) -> bool:
        del lparam
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value.strip()
        if title:
            windows.append((int(hwnd), title))
        return True

    user32.EnumWindows(callback, 0)
    return windows


def _get_foreground_window() -> int:
    try:
        return int(_user32().GetForegroundWindow())
    except Exception:  # noqa: BLE001
        return 0


def _restore_window(hwnd: int) -> None:
    if not hwnd:
        return
    try:
        user32 = _user32()
        user32.ShowWindow(hwnd, 9)
        user32.SetForegroundWindow(hwnd)
    except Exception:  # noqa: BLE001 - restoring focus is best-effort
        return


def _tap_key(vk: int, modifiers: list[int] | None = None) -> None:
    user32 = _user32()
    mods = modifiers or []
    for mod in mods:
        user32.keybd_event(mod, 0, 0, 0)
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, 2, 0)
    for mod in reversed(mods):
        user32.keybd_event(mod, 0, 2, 0)


def _clipboard() -> Any:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if not isinstance(app, QApplication):
        raise TypeError("GUI clipboard is unavailable.")
    return app.clipboard()


class SkillManager:
    def __init__(
        self,
        approval_callback: ApprovalCallback | None = None,
        memory_store: MemoryStore | None = None,
        mcp_path: Path | None = None,
    ) -> None:
        self.approval_callback = approval_callback
        self.memory_store = memory_store or MemoryStore()
        self.mcp_store = McpStore(mcp_path)
        self.enabled = True
        self.clients: dict[str, McpClient] = {}
        self.mcp_tools: dict[str, dict[str, Any]] = {}
        self.errors: list[str] = []
        self._lock = threading.Lock()

    def servers(self) -> list[dict[str, Any]]:
        return self.mcp_store.load()

    def set_servers(self, servers: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.mcp_store.save(servers)
        return self.refresh_mcp()

    def refresh_mcp(self) -> list[dict[str, Any]]:
        self.close_clients()
        self.mcp_tools = {}
        self.errors = []
        for server in self.servers():
            if not server.get("enabled", True):
                continue
            name = server["name"]
            client = McpClient(
                name,
                server["command"],
                server.get("args"),
                server.get("env"),
            )
            try:
                tools = client.list_tools()
            except McpError as exc:
                self.errors.append(str(exc))
                client.close()
                continue
            self.clients[name] = client
            safe_server = _safe_server_prefix(name)
            for tool in tools:
                full_name = f"mcp.{safe_server}.{tool['name']}"
                self.mcp_tools[full_name] = {
                    "name": full_name,
                    "server": name,
                    "tool": tool["name"],
                    "description": tool["description"] or f"MCP tool {tool['name']}",
                    "parameters": tool["input_schema"],
                }
        return self.list_tools()

    def close_clients(self) -> None:
        for client in self.clients.values():
            client.close()
        self.clients = {}

    def close(self) -> None:
        self.close_clients()

    def list_tools(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        for name, spec in BUILTIN_TOOLS.items():
            tools.append(
                {
                    "name": name,
                    "description": spec["description"],
                    "parameters": spec["parameters"],
                    "source": "builtin",
                }
            )
        for name, spec in sorted(self.mcp_tools.items()):
            tools.append(
                {
                    "name": name,
                    "description": spec["description"],
                    "parameters": spec["parameters"],
                    "source": f"mcp:{spec['server']}",
                }
            )
        return tools

    def has_tool(self, name: str) -> bool:
        return name in BUILTIN_TOOLS or name in self.mcp_tools

    def tool_prompt(self) -> str:
        if not self.enabled:
            return ""
        tools = self.list_tools()
        if not tools:
            return ""
        lines = [
            (
                "You can use skills/tools when they help. To call a tool, respond with ONLY one "
                'JSON object and nothing else: {"tool":"tool_name","arguments":{...}}.'
            ),
            (
                "Never invent a tool name, and only use a tool when the user asked for an action "
                "or it is clearly needed. Tools may see or operate on the user's desktop; each "
                "call asks the user for permission. After a tool result is provided, answer the "
                "user normally."
            ),
            "Available tools:",
        ]
        for tool in tools:
            description = tool["description"].replace("\n", " ")[:220]
            params = json.dumps(tool["parameters"], ensure_ascii=False)[:260]
            lines.append(f"- {tool['name']}: {description} | parameters: {params}")
        return "\n".join(lines)

    def _approve(self, name: str, description: str, arguments: dict[str, Any]) -> bool:
        if self.approval_callback is None:
            return False
        return bool(self.approval_callback(name, description, arguments))

    def execute(self, name: str, arguments: dict[str, Any]) -> str:
        if not self.has_tool(name):
            return f"ERROR: unknown skill {name!r}."
        args = arguments if isinstance(arguments, dict) else {}
        description = (
            BUILTIN_TOOLS[name]["description"]
            if name in BUILTIN_TOOLS
            else self.mcp_tools[name]["description"]
        )
        foreground = _get_foreground_window() if sys.platform == "win32" else 0
        if not self._approve(name, description, args):
            return "Permission denied by the user. Do not retry without asking first."
        if name in BUILTIN_TOOLS:
            try:
                return self._execute_builtin(name, args, foreground)
            except Exception as exc:  # noqa: BLE001 - tool failures become model-visible text
                return f"ERROR: {type(exc).__name__}: {exc}"
        spec = self.mcp_tools[name]
        client = self.clients.get(spec["server"])
        if client is None:
            return f"ERROR: MCP server {spec['server']!r} is not connected."
        try:
            return client.call_tool(spec["tool"], args)
        except McpError as exc:
            return f"ERROR: {exc}"

    def _execute_builtin(self, name: str, args: dict[str, Any], foreground: int) -> str:
        if name == "desktop.list_windows":
            if sys.platform != "win32":
                return _windows_only(name)
            windows = _enum_windows()
            titles = [title for _, title in windows[:50]]
            return "\n".join(titles) if titles else "No visible windows."
        if name == "desktop.focus_window":
            needle = str(args.get("title") or "").strip().lower()
            if not needle:
                return "ERROR: title is required."
            if sys.platform != "win32":
                return _windows_only(name)
            for hwnd, title in _enum_windows():
                if needle in title.lower():
                    user32 = _user32()
                    user32.ShowWindow(hwnd, 9)
                    user32.SetForegroundWindow(hwnd)
                    return f"Focused window: {title}"
            return f"No visible window matched {needle!r}."
        if name == "desktop.open_app":
            app_name = str(args.get("app") or "").strip().lower()
            target = _APP_ALLOWLIST.get(app_name)
            if target is None:
                allowed = ", ".join(sorted(_APP_ALLOWLIST))
                return f"ERROR: app is not allow-listed. Allowed: {allowed}."
            startfile = getattr(os, "startfile", None)
            if startfile is None:
                return "ERROR: app launching is only supported on Windows."
            startfile(target)
            return f"Opened {app_name}."
        if name == "desktop.open_url":
            url = str(args.get("url") or "").strip()
            parts = urlsplit(url)
            if parts.scheme not in {"http", "https"} or not parts.hostname:
                return "ERROR: only http(s) URLs with a host are allowed."
            if len(url) > 2000:
                return "ERROR: URL is too long."
            if not webbrowser.open(url):
                return "ERROR: could not open the URL."
            return f"Opened {url} in the browser."
        if name == "desktop.type_text":
            text = str(args.get("text") or "")
            if not text:
                return "ERROR: text is required."
            if len(text) > 4000:
                return "ERROR: text is too long (max 4000 characters)."
            if sys.platform != "win32":
                return _windows_only(name)
            _restore_window(foreground)
            time.sleep(0.25)
            _clipboard().setText(text)
            _tap_key(ord("V"), [0x11])
            return "Typed the text into the focused window."
        if name == "desktop.press_keys":
            combo = str(args.get("keys") or "").strip().lower()
            tokens = [part.strip() for part in combo.split("+") if part.strip()]
            if not tokens:
                return "ERROR: keys is required."
            modifiers: list[int] = []
            key_vk: int | None = None
            for part in tokens:
                if part in _MODIFIERS:
                    modifiers.append(_MODIFIERS[part])
                elif part in _VK:
                    key_vk = _VK[part]
                elif len(part) == 1 and part in _ALLOWED_KEYS:
                    key_vk = ord(part.upper())
                else:
                    return f"ERROR: key {part!r} is not allowed."
            if key_vk is None:
                return "ERROR: a non-modifier key is required."
            if sys.platform != "win32":
                return _windows_only(name)
            _restore_window(foreground)
            time.sleep(0.25)
            _tap_key(key_vk, modifiers)
            return f"Pressed {combo}."
        if name == "desktop.read_clipboard":
            return _clipboard().text() or "(clipboard is empty)"
        if name == "desktop.write_clipboard":
            text = str(args.get("text") or "")
            _clipboard().setText(text[:100_000])
            return "Clipboard updated."
        if name == "memory.add":
            text = str(args.get("text") or "").strip()
            if not text:
                return "ERROR: text is required."
            category = str(args.get("category") or "general")
            self.memory_store.add(text, category)
            return f"Saved to memory: {text}"
        if name == "voice.speak":
            from .voice import synthesize_speech

            text = str(args.get("text") or "").strip()
            if not text:
                return "ERROR: text is required."
            ok, message = synthesize_speech(text[:2000])
            return message if ok else f"ERROR: {message}"
        return f"ERROR: unknown skill {name!r}."
