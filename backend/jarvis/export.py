"""Conversation and workspace exports (Markdown + JSON) for JARVIS."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from .storage import SqliteStore

EXPORT_APP = "JARVIS"


def _stamp(value: Any) -> str:
    return str(value or "")[:19].replace("T", " ")


def conversation_markdown(session: dict[str, Any]) -> str:
    title = str(session.get("title") or "Untitled conversation")
    lines: list[str] = [
        f"# {title}",
        "",
        f"- Agent: `{session.get('agent_id') or 'jarvis'}`",
        f"- Model: `{session.get('model_id') or 'auto'}`",
        f"- Created: {_stamp(session.get('created_at'))}",
        f"- Messages: {len(session.get('messages') or [])}",
        "",
        "---",
        "",
    ]
    for message in session.get("messages") or []:
        role = str(message.get("role") or "assistant")
        heading = {"user": "User", "assistant": "JARVIS", "system": "System"}.get(role, role.title())
        metadata = message.get("metadata") or {}
        lines.append(f"## {heading} · {_stamp(message.get('created_at'))}")
        lines.append("")
        images = metadata.get("images") if isinstance(metadata, dict) else None
        if isinstance(images, list) and images:
            lines.append(f"*[{len(images)} image(s) attached]*")
            lines.append("")
        content = str(message.get("content") or "").strip()
        lines.append(content or "*(empty)*")
        lines.append("")
        if isinstance(metadata, dict):
            sources = metadata.get("sources") or []
            if isinstance(sources, list) and sources:
                lines.append("**Sources**")
                for source in sources:
                    if not isinstance(source, dict):
                        continue
                    marker = source.get("marker") or f"K{source.get('index', '?')}"
                    lines.append(
                        f"- [{marker}] {source.get('title') or 'Untitled'} "
                        f"({source.get('source') or 'knowledge base'})"
                    )
                lines.append("")
            tools = metadata.get("tool_trace") or []
            if isinstance(tools, list) and tools:
                lines.append("**Tool activity**")
                for entry in tools:
                    if not isinstance(entry, dict):
                        continue
                    status = entry.get("status") or ("ok" if entry.get("ok") else "failed")
                    lines.append(
                        f"- `{entry.get('tool')}` — {status}"
                        + (f" ({entry.get('duration_ms')} ms)" if entry.get("duration_ms") else "")
                    )
                lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def backup_markdown(storage: SqliteStore) -> str:
    now = datetime.now(UTC).isoformat()
    sessions, total = storage.list_sessions_detailed(limit=500, offset=0)
    stats = storage.stats()
    lines: list[str] = [
        "# JARVIS workspace export",
        "",
        f"- Exported: {now}",
        f"- Conversations: {stats.get('conversations', 0)}",
        f"- Messages: {stats.get('messages', 0)}",
        f"- Memories: {stats.get('memories', 0)}",
        f"- Knowledge documents: {stats.get('documents', 0)}",
        f"- Automations: {stats.get('tasks', 0)}",
        "",
    ]
    memories = storage.list_memories(limit=5000)
    if memories:
        lines.extend(["## Memory vault", ""])
        for memory in memories:
            pin = "📌 " if memory.get("pinned") else ""
            lines.append(f"- {pin}[{memory.get('category', 'fact')}] {memory.get('content')}")
        lines.append("")
    docs = storage.list_docs()
    if docs:
        lines.extend(["## Knowledge base", ""])
        for doc in docs:
            lines.append(
                f"- {doc.get('title')} — {doc.get('chunks')} chunk(s), "
                f"{doc.get('chars')} chars ({doc.get('source')})"
            )
        lines.append("")
    lines.extend(["## Conversations", ""])
    for summary in sessions[: min(len(sessions), 100)]:
        session = storage.get_session(str(summary["session_id"]))
        if session is not None:
            lines.append(conversation_markdown(session))
            lines.append("---")
            lines.append("")
    if total > len(sessions):
        lines.append(f"*{total - len(sessions)} older conversation(s) not included.*")
    return "\n".join(lines).rstrip() + "\n"


def backup_json(storage: SqliteStore, *, conversation_id: str | None = None) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    if conversation_id:
        session = storage.get_session(conversation_id)
        if session is None:
            raise KeyError(conversation_id)
        return {
            "app": EXPORT_APP,
            "version": 2,
            "exported_at": now,
            "conversation": session,
        }
    sessions: list[dict[str, Any]] = []
    offset = 0
    while offset < 5000:
        batch, total = storage.list_sessions_detailed(limit=100, offset=offset)
        if not batch:
            break
        for summary in batch:
            session = storage.get_session(str(summary["session_id"]))
            if session is not None:
                sessions.append(session)
        offset += len(batch)
        if offset >= total:
            break
    return {
        "app": EXPORT_APP,
        "version": 2,
        "exported_at": now,
        "stats": storage.stats(),
        "memories": storage.list_memories(limit=5000),
        "documents": storage.list_docs(),
        "agents": storage.list_custom_agents(),
        "tasks": storage.list_tasks(),
        "conversations": sessions,
    }


def export_markdown(storage: SqliteStore, *, conversation_id: str | None = None) -> str:
    if conversation_id:
        session = storage.get_session(conversation_id)
        if session is None:
            raise KeyError(conversation_id)
        return conversation_markdown(session)
    return backup_markdown(storage)


def export_json_text(storage: SqliteStore, *, conversation_id: str | None = None) -> str:
    payload = backup_json(storage, conversation_id=conversation_id)
    return json.dumps(payload, ensure_ascii=False, indent=2)


__all__ = [
    "backup_json",
    "backup_markdown",
    "conversation_markdown",
    "export_json_text",
    "export_markdown",
]
