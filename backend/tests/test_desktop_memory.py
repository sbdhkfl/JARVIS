from __future__ import annotations

from pathlib import Path

from jarvis.desktop.memory import MemoryStore


def test_memory_store_add_toggle_delete_and_prompt(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memories.json")
    assert store.system_prompt() == ""
    store.add("My favorite color is cyan", "fact")
    store.add("Reply briefly", "instruction")
    items = store.load()
    assert [item["text"] for item in items] == ["Reply briefly", "My favorite color is cyan"]
    prompt = store.system_prompt()
    assert "My favorite color is cyan" in prompt
    assert "[instruction] Reply briefly" in prompt

    instruction_id = next(item["id"] for item in items if item["category"] == "instruction")
    store.set_active(instruction_id, False)
    assert "Reply briefly" not in store.system_prompt()
    store.delete(instruction_id)
    assert all(item["text"] != "Reply briefly" for item in store.load())


def test_memory_store_ignores_blank_and_normalizes_category(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memories.json")
    store.add("   ", "fact")
    store.add("Use local models", "not-a-real-category")
    items = store.load()
    assert len(items) == 1
    assert items[0]["category"] == "general"
