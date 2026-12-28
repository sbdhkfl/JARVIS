"""T-102 persistence: file-backed SQLite, migrations, restart, retention, conversations.

Every test here uses a real temporary file except `test_in_memory_store_*`, which exist to prove
the same implementation serves tests (no in-memory double).
"""

from __future__ import annotations

import asyncio
import shutil
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import FakeProvider
from fastapi.testclient import TestClient
from jarvis.api import create_app
from jarvis.config import Settings
from jarvis.storage import MAX_STORED_EVENTS, SqliteStore, StoreError, utc_cutoff

KEY = {"Idempotency-Key": "persistence-key-1"}


@pytest.fixture
def db_file() -> Iterator[Path]:
    # A fixed path under the workspace: this sandbox refuses SQLite files in pytest's tmp_path
    # and in any directory created by mkdtemp. Cleaned per test, deleted by the exit check (P-10).
    directory = Path(__file__).resolve().parents[2] / "data" / "test-store"
    # The fixture that keeps a :memory: database open needs a moment on Windows to release it.
    for _ in range(20):
        try:
            shutil.rmtree(directory)
            break
        except FileNotFoundError:
            break
        except OSError:
            time.sleep(0.05)
    directory.mkdir(parents=True, exist_ok=True)
    try:
        yield directory / "jarvis.db"
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def body(text: str = "hello") -> dict[str, object]:
    return {
        "model_id": "fake-1",
        "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}],
    }


def make_app(db_file: Path, provider: FakeProvider | None = None) -> TestClient:
    app = create_app(
        settings=Settings(default_model="fake-1"),
        providers=[provider or FakeProvider()],
        database_file=str(db_file),
    )
    return TestClient(app)


# P-2 --------------------------------------------------------------------------------
def test_migrations_create_schema(db_file: Path) -> None:
    store = SqliteStore(db_file)
    store.migrate()
    assert store.schema_version() == 2
    with sqlite3.connect(db_file) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {
        "runs",
        "sessions",
        "messages",
        "schema_migrations",
        "memories",
        "knowledge_docs",
        "knowledge_chunks",
        "custom_agents",
        "scheduled_tasks",
    } <= tables


def test_migrations_idempotent(db_file: Path) -> None:
    store = SqliteStore(db_file)
    store.migrate()
    session = store.create_session("kept")
    store.migrate()
    assert store.get_session(session) is not None
    assert store.schema_version() == 2


# P-3 --------------------------------------------------------------------------------
def test_failed_migration_rolls_back(db_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    broken = ("CREATE TABLE half_done (id INTEGER)", "CREATE TABLE runs (this is not sql")
    # A fresh file so the broken migration is always pending, whatever earlier tests applied.
    fresh = db_file.with_name("failed-migration.db")
    monkeypatch.setattr("jarvis.storage._MIGRATIONS", ((1, ()), (2, broken)))
    store = SqliteStore(fresh)
    with pytest.raises(StoreError, match="migration 2"):
        store.migrate()
    with sqlite3.connect(fresh) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        versions = [row[0] for row in db.execute("SELECT version FROM schema_migrations")]
    assert "half_done" not in tables
    assert 2 not in versions


# P-4 --------------------------------------------------------------------------------
def test_runs_survive_restart(db_file: Path) -> None:
    with make_app(db_file) as client:
        created = client.post("/api/v1/runs", json=body("remember me"), headers=KEY)
        assert created.status_code == 202
        run_id = created.json()["run_id"]
        for _ in range(50):
            state = client.get(f"/api/v1/runs/{run_id}").json()["state"]
            if state in {"succeeded", "failed", "cancelled", "timed_out"}:
                break

    # A new app (and a new store) on the same file: the run and its events are still there.
    with make_app(db_file) as client:
        reread = client.get(f"/api/v1/runs/{run_id}")
        assert reread.status_code == 200
        assert reread.json()["state"] == "succeeded"
        assert reread.json()["result"]["content"] == "echo: remember me"
        events = client.get(f"/api/v1/runs/{run_id}/events")
        assert "run.completed" in events.text
        replay = client.post("/api/v1/runs", json=body("remember me"), headers=KEY)
        assert replay.headers.get("idempotent-replay") == "true"
        assert replay.json()["run_id"] == run_id


def test_interrupted_run_is_recovered_as_failed(db_file: Path) -> None:
    store = SqliteStore(db_file)
    store.migrate()
    store.claim_idempotency_key("crash-key-0001", "deadbeef")
    assert list(store.unfinished_runs())

    with make_app(db_file) as client:  # startup recovery runs here
        # Recovery is a clean terminal failure, so the key can be used again: a retry works.
        replay = client.post("/api/v1/runs", json=body(), headers={"Idempotency-Key": "crash-key-0001"})
        assert replay.status_code == 202
        assert replay.json()["run_id"] != "deadbeef"
        recovered = client.get("/api/v1/runs/deadbeef").json()
        assert recovered["state"] == "failed"
        assert recovered["error"]["code"] == "interrupted"


def test_event_replay_after_restart(db_file: Path) -> None:
    with make_app(db_file) as client:
        client.post("/api/v1/runs", json=body("first"), headers=KEY)
    with make_app(db_file) as client:
        events = client.get("/api/v1/events").json()
        assert [event["type"] for event in events][:1] == ["run.started"]
        assert {"run.started", "run.completed"} <= {event["type"] for event in events}
        last = events[-1]["event_id"]
        assert client.get("/api/v1/events", headers={"Last-Event-ID": last}).json() == []


# P-5 --------------------------------------------------------------------------------
def test_concurrent_writes_are_ordered(db_file: Path) -> None:
    store = SqliteStore(db_file)
    store.migrate()
    session = store.create_session("concurrent")

    async def writer(index: int) -> None:
        await asyncio.sleep(0.001 * index)
        store.add_message(session, "user", f"message {index}")

    async def run_all() -> None:
        await asyncio.gather(*(writer(index) for index in range(8)))

    asyncio.run(run_all())
    messages = store.get_session(session)["messages"]
    assert [m["seq"] for m in messages] == list(range(1, 9))
    assert len({m["content"] for m in messages}) == 8


# P-6 --------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text",
    [
        "'; DROP TABLE messages; --",
        "\" OR 1=1 --",
        r"\ud83d\ude00 emoji \u4f60\u597d\u4e16\u754c \u0645\u0631\u062d\u0628\u0627",
        "x" * 100_000,
    ],
)
def test_hostile_text_round_trips(db_file: Path, text: str) -> None:
    with make_app(db_file) as client:
        session = client.post("/conversations", json={"title": None}).json()["session_id"]
        added = client.post(f"/conversations/{session}/messages", json={"role": "user", "content": text})
        assert added.status_code == 201
        stored = client.get(f"/conversations/{session}").json()["messages"]
    assert stored[0]["content"] == text
    assert stored[0]["seq"] == 1


# P-7 --------------------------------------------------------------------------------
def test_delete_cascades(db_file: Path) -> None:
    store = SqliteStore(db_file)
    store.migrate()
    session = store.create_session("gone")
    store.add_message(session, "user", "orphan?")
    store.delete_session(session)
    with sqlite3.connect(db_file) as db:
        left = db.execute("SELECT COUNT(*) FROM messages WHERE session_id = ?", (session,)).fetchone()
    assert left[0] == 0


# P-8 --------------------------------------------------------------------------------
def test_retention_evicts_old_rows(db_file: Path) -> None:
    store = SqliteStore(db_file)
    store.migrate()
    session = store.create_session("old but empty")
    store.add_message(session, "user", "old message")
    with sqlite3.connect(db_file) as db:
        past = utc_cutoff(10)
        db.execute("UPDATE messages SET created_at = ?", (past,))
        db.execute("UPDATE sessions SET created_at = ?", (past,))
        db.execute(
            "INSERT INTO runs (run_id, correlation_id, request_fingerprint, state, created_at) "
            "VALUES ('old-run','c','','succeeded',?)",
            (past,),
        )

    removed = store.evict(run_days=1, message_days=1, session_days=0.0001)
    assert removed == 2  # the old run and the old message; the now non-empty session stays
    assert store.load_run("old-run") is None
    assert store.get_session(session)["messages"] == []


def test_retention_never_deletes_named_conversations(db_file: Path) -> None:
    store = SqliteStore(db_file)
    store.migrate()
    named = store.create_session("mine")
    with sqlite3.connect(db_file) as db:
        db.execute("UPDATE sessions SET created_at = ?", (utc_cutoff(3650),))
    store.evict(run_days=1, message_days=1, session_days=1)
    assert store.get_session(named) is not None


def test_events_are_bounded_per_run(db_file: Path) -> None:
    store = SqliteStore(db_file)
    store.migrate()
    store.claim_idempotency_key("bounded-key-1", "bounded-run")

    class Fake:
        run_id = "bounded-run"
        correlation_id = "c"
        request_fingerprint = ""
        provider_id = "fake"
        model_id = "fake-1"
        state = "succeeded"
        created_at = utc_cutoff(0)
        started_at = None
        ended_at = None
        result = None
        error = None

        def __init__(self) -> None:
            self.events = [
                {"event_id": str(index)} for index in range(MAX_STORED_EVENTS + 50)
            ]

    store.save_run(Fake())
    record = store.load_run("bounded-run")
    assert record is not None
    assert len(record.events) == MAX_STORED_EVENTS


# P-9 --------------------------------------------------------------------------------
def test_session_id_still_requires_ownership(db_file: Path) -> None:
    with make_app(db_file) as client:
        response = client.post(
            "/api/v1/runs", json={**body(), "session_id": "abc"}, headers=KEY
        )
    assert response.status_code == 422
    assert "session ownership" in response.text


# P-10 -------------------------------------------------------------------------------
def test_store_connections_are_closed(db_file: Path) -> None:
    store = SqliteStore(db_file)
    store.migrate()
    for _ in range(20):
        store.create_session()
    store.close()
    # Windows refuses to delete a file another handle still holds open: this is the leak check.
    db_file.unlink()
    assert not db_file.exists()


# P-11 -------------------------------------------------------------------------------
def test_app_uses_the_same_store_in_tests_and_production(db_file: Path) -> None:
    """The app fixture path and the production path must be the same class and the same file."""
    with make_app(db_file) as client:
        client.post("/conversations", json={"title": "prod shape"})
    with sqlite3.connect(db_file) as db:
        titles = [row[0] for row in db.execute("SELECT title FROM sessions")]
    assert titles == ["prod shape"]


def test_in_memory_store_is_still_queryable() -> None:
    store = SqliteStore(":memory:")
    store.migrate()
    session = store.create_session("mem")
    store.add_message(session, "user", "hi")
    assert store.get_session(session)["messages"][0]["content"] == "hi"
    store.close()
