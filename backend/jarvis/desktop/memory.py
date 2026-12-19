"""Local long-term memory vault for the desktop app.

Memories live in a small JSON file inside the app's writable state folder. They are injected
into the system prompt of desktop chats; no network service is involved.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..config import writable_state_dir

CATEGORIES = ("preference", "fact", "instruction", "work", "general")


class MemoryStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (writable_state_dir() / "memories.json")

    def load(self) -> list[dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(raw, list):
            return []
        items: list[dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            items.append(
                {
                    "id": str(item.get("id") or uuid4().hex),
                    "text": text,
                    "category": str(item.get("category") or "general"),
                    "active": bool(item.get("active", True)),
                    "created_at": str(item.get("created_at") or datetime.now(UTC).isoformat()),
                }
            )
        return items

    def save(self, items: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(items, indent=2), encoding="utf-8")
        temp.replace(self.path)

    def add(self, text: str, category: str = "general") -> list[dict[str, Any]]:
        clean = text.strip()
        if not clean:
            return self.load()
        items = self.load()
        items.insert(
            0,
            {
                "id": uuid4().hex,
                "text": clean[:2000],
                "category": category if category in CATEGORIES else "general",
                "active": True,
                "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            },
        )
        self.save(items)
        return items

    def delete(self, memory_id: str) -> list[dict[str, Any]]:
        items = [item for item in self.load() if item["id"] != memory_id]
        self.save(items)
        return items

    def set_active(self, memory_id: str, active: bool) -> list[dict[str, Any]]:
        items = self.load()
        for item in items:
            if item["id"] == memory_id:
                item["active"] = active
        self.save(items)
        return items

    def update(self, memory_id: str, text: str, category: str) -> list[dict[str, Any]]:
        clean = text.strip()
        if not clean:
            return self.load()
        items = self.load()
        for item in items:
            if item["id"] == memory_id:
                item["text"] = clean[:2000]
                item["category"] = category if category in CATEGORIES else "general"
        self.save(items)
        return items

    def system_prompt(self) -> str:
        active = [item for item in self.load() if item.get("active")]
        if not active:
            return ""
        lines = [
            "You are JARVIS, a precise, helpful local-first AI assistant.",
            "Use these saved long-term memories when they are relevant:",
        ]
        lines.extend(f"- [{item['category']}] {item['text']}" for item in active[:40])
        return "\n".join(lines)
