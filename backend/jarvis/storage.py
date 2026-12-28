"""SQLite storage: one local file, ordered migrations, no ORM and no new dependency (T-102).

Everything the app must remember lives here: runs, their events, conversations and messages.
`facts` (long-term memory) waits for the memory milestone (ADR-013).

Rules enforced here, not in callers:
- Migrations are ordered and each runs in one transaction; a failing migration commits nothing
  and is recorded as failed, so the next start reports the problem instead of a half schema.
- Every query is parameterized; nothing is formatted into SQL.
- One short connection per statement (WAL for concurrent SSE readers, foreign keys on).
- `shortcut:` events belong to their run (no separate table) and the last MAX_STORED_EVENTS are
  kept; split the table if a run ever needs thousands of events.
- `shortcut:` retention deletes only message-less, unnamed conversations older than their TTL.
  Conversations the user created or filled are never deleted automatically (data loss is worse
  than disk use).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

MAX_STORED_EVENTS = 1000
_TERMINAL = "'succeeded','failed','cancelled','timed_out'"

# (version, statements). Append only; never edit a shipped migration.
_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        1,
        (
            """
            CREATE TABLE runs (
                run_id TEXT PRIMARY KEY,
                correlation_id TEXT NOT NULL,
                idempotency_key TEXT UNIQUE,
                request_fingerprint TEXT NOT NULL,
                provider_id TEXT,
                model_id TEXT,
                state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                started_at TEXT,
                ended_at TEXT,
                result TEXT,
                error TEXT,
                events TEXT NOT NULL DEFAULT '[]'
            )
            """,
            "CREATE INDEX runs_created_at ON runs(created_at)",
            """
            CREATE TABLE sessions (
                session_id TEXT PRIMARY KEY,
                title TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE messages (
                message_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
                seq INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (session_id, seq)
            )
            """,
            "CREATE INDEX messages_session ON messages(session_id, seq)",
        ),
    ),
    (
        2,
        (
            # Mark VII: rich conversations, long-term memory, local knowledge, custom agents
            # and scheduled automations. Additive only: v1 databases upgrade in place.
            "ALTER TABLE sessions ADD COLUMN agent_id TEXT NOT NULL DEFAULT 'jarvis'",
            "ALTER TABLE sessions ADD COLUMN model_id TEXT",
            "ALTER TABLE sessions ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE messages ADD COLUMN metadata TEXT",
            """
            CREATE TABLE memories (
                memory_id TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'fact',
                pinned INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT 'manual',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX memories_pinned ON memories(pinned, updated_at)",
            """
            CREATE TABLE knowledge_docs (
                doc_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'manual',
                mime TEXT,
                chars INTEGER NOT NULL DEFAULT 0,
                chunks INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE knowledge_chunks (
                chunk_id TEXT PRIMARY KEY,
                doc_id TEXT NOT NULL REFERENCES knowledge_docs(doc_id) ON DELETE CASCADE,
                seq INTEGER NOT NULL,
                content TEXT NOT NULL,
                UNIQUE (doc_id, seq)
            )
            """,
            "CREATE INDEX knowledge_chunks_doc ON knowledge_chunks(doc_id, seq)",
            """
            CREATE TABLE custom_agents (
                agent_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                tagline TEXT NOT NULL DEFAULT '',
                system_prompt TEXT NOT NULL,
                tools TEXT NOT NULL DEFAULT '[]',
                icon TEXT NOT NULL DEFAULT 'bot',
                accent TEXT NOT NULL DEFAULT '#f5c451',
                temperature REAL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE scheduled_tasks (
                task_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                prompt TEXT NOT NULL,
                agent_id TEXT NOT NULL DEFAULT 'jarvis',
                model_id TEXT,
                schedule_type TEXT NOT NULL,
                schedule_at TEXT,
                every_minutes INTEGER,
                time_of_day TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                next_run_at TEXT,
                last_run_at TEXT,
                last_status TEXT,
                last_result TEXT,
                run_count INTEGER NOT NULL DEFAULT 0
            )
            """,
            "CREATE INDEX scheduled_tasks_due ON scheduled_tasks(enabled, next_run_at)",
        ),
    ),
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def utc_cutoff(days: float) -> str:
    """ISO timestamp `days` before now, comparable to the stored ISO strings."""
    return datetime.fromtimestamp(datetime.now(UTC).timestamp() - days * 86400, UTC).isoformat()


class StoreError(RuntimeError):
    """Storage failed. Message is safe to surface (it never contains SQL or user data)."""


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    correlation_id: str
    request_fingerprint: str
    provider_id: str | None
    model_id: str | None
    state: str
    created_at: str
    started_at: str | None
    ended_at: str | None
    result: dict[str, Any] | None
    error: dict[str, Any] | None
    events: list[dict[str, Any]]


def _connect(path: Path, *, wal: bool) -> sqlite3.Connection:
    try:
        connection = sqlite3.connect(path, timeout=5.0, isolation_level=None)
    except sqlite3.Error as exc:
        raise StoreError(f"cannot open the database: {type(exc).__name__}") from None
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    if wal:
        connection.execute("PRAGMA journal_mode = WAL")  # concurrent SSE readers
    return connection


def _connect_uri(uri: Path) -> sqlite3.Connection:
    try:
        connection = sqlite3.connect(str(uri), uri=True, timeout=5.0, isolation_level=None)
    except sqlite3.Error as exc:
        raise StoreError(f"cannot open the database: {type(exc).__name__}") from None
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


class SqliteStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        # An in-memory database lives while one connection does: keep one open.
        self._keep: sqlite3.Connection | None = None
        if str(path) == ":memory:":
            self.path = Path(f"file:jarvis-mem-{uuid4().hex}?mode=memory&cache=shared")
            self._keep = _connect_uri(self.path)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- schema
    def migrate(self) -> None:
        with closing(self._open()) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS failed_migrations ("
                "version INTEGER PRIMARY KEY, failed_at TEXT NOT NULL)"
            )
            applied = {row[0] for row in db.execute("SELECT version FROM schema_migrations")}
            failed = {row[0] for row in db.execute("SELECT version FROM failed_migrations")}
            for version, statements in _MIGRATIONS:
                if version in applied:
                    continue
                if version in failed:
                    raise StoreError(f"migration {version} failed previously; reset the database")
                try:
                    db.execute("BEGIN")
                    for statement in statements:
                        db.execute(statement)
                    db.execute(
                        "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                        (version, _now()),
                    )
                    db.execute("COMMIT")
                except sqlite3.Error as exc:
                    db.execute("ROLLBACK")
                    _mark_failed(db, version)
                    raise StoreError(f"migration {version} failed: {type(exc).__name__}") from None

    def schema_version(self) -> int:
        with closing(self._open()) as db:
            row = db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
        return int(row[0] or 0) if row else 0

    # ---------------------------------------------------------------- runs
    def save_run(self, run: Any) -> None:
        # UPDATE, never INSERT OR REPLACE: REPLACE deletes the row, which would drop the
        # idempotency key that makes replay work.
        self._write(
            "UPDATE runs SET correlation_id = ?, request_fingerprint = ?, provider_id = ?, "
            "model_id = ?, state = ?, created_at = ?, started_at = ?, ended_at = ?, result = ?, "
            "error = ?, events = ? WHERE run_id = ?",
            (
                run.correlation_id,
                run.request_fingerprint,
                run.provider_id,
                run.model_id,
                run.state,
                run.created_at,
                run.started_at,
                run.ended_at,
                _dumps(run.result),
                _dumps(run.error),
                _dumps(run.events[-MAX_STORED_EVENTS:]),
                run.run_id,
            ),
        )

    def claim_idempotency_key(self, key: str, run_id: str) -> str | None:
        """Return the run that already owns `key`, or claim it for `run_id` and return None."""
        try:
            self._write(
                "INSERT INTO runs (run_id, correlation_id, idempotency_key, request_fingerprint, "
                "state, created_at) VALUES (?, '', ?, '', 'queued', ?)",
                (run_id, key, _now()),
            )
        except StoreError:
            owner = self.run_owner_of_key(key)
            if owner is None:  # pragma: no cover - only the unique index can reject this insert
                raise
            return owner
        return None

    def release_claim(self, run_id: str) -> None:
        self._write("UPDATE runs SET idempotency_key = NULL WHERE run_id = ?", (run_id,))

    def load_run(self, run_id: str) -> RunRecord | None:
        with closing(self._open()) as db:
            row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return None if row is None else _record(row)

    def run_owner_of_key(self, key: str) -> str | None:
        with closing(self._open()) as db:
            row = db.execute("SELECT run_id FROM runs WHERE idempotency_key = ?", (key,)).fetchone()
        return None if row is None else str(row[0])

    def find_idempotent_run(self, key: str) -> RunRecord | None:
        owner = self.run_owner_of_key(key)
        return None if owner is None else self.load_run(owner)

    def unfinished_runs(self) -> Iterator[RunRecord]:
        """Non-terminal runs: after a restart nothing can still be executing them."""
        with closing(self._open()) as db:
            rows = db.execute("SELECT run_id FROM runs WHERE state NOT IN (" + _TERMINAL + ")")
            run_ids = [str(row[0]) for row in rows.fetchall()]
        for run_id in run_ids:
            record = self.load_run(run_id)
            if record is not None:
                yield record

    def recent_events(self, after: str | None, limit: int) -> list[dict[str, Any]]:
        """Run events from the newest runs, oldest first; `after` skips what the client saw."""
        with closing(self._open()) as db:
            rows = db.execute(
                "SELECT events FROM runs WHERE events != '[]' ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        events = [event for row in rows for event in (_loads(row["events"]) or [])]
        events.sort(key=lambda event: (event.get("occurred_at", ""), event.get("event_id", "")))
        if after:
            seen = [index for index, event in enumerate(events) if event.get("event_id") == after]
            events = events[seen[-1] + 1 :] if seen else events
        return events[-limit:]

    # ---------------------------------------------------------------- conversations
    def create_session(
        self,
        title: str | None = None,
        *,
        agent_id: str = "jarvis",
        model_id: str | None = None,
    ) -> str:
        session_id = _new_id()
        now = _now()
        self._write(
            "INSERT INTO sessions (session_id, title, created_at, updated_at, agent_id, model_id) "
            "VALUES (?,?,?,?,?,?)",
            (session_id, title, now, now, agent_id, model_id),
        )
        return session_id

    def list_sessions(self, limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
        with closing(self._open()) as db:
            total = int(db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
            rows = db.execute(
                "SELECT * FROM sessions ORDER BY updated_at DESC, session_id LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [dict(row) for row in rows], total

    def list_sessions_detailed(self, limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
        """Conversation list for the cockpit: pinned first, with preview and message count."""
        with closing(self._open()) as db:
            total = int(db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
            rows = db.execute(
                "SELECT s.*, "
                "(SELECT COUNT(*) FROM messages m WHERE m.session_id = s.session_id) AS message_count, "
                "(SELECT m.content FROM messages m WHERE m.session_id = s.session_id "
                " ORDER BY m.seq DESC LIMIT 1) AS last_message "
                "FROM sessions s ORDER BY s.pinned DESC, s.updated_at DESC, s.session_id LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            last = item.get("last_message")
            item["last_message"] = (str(last)[:180] if last is not None else None)
            items.append(item)
        return items, total

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with closing(self._open()) as db:
            row = db.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if row is None:
                return None
            session: dict[str, Any] = dict(row)
            messages: list[dict[str, Any]] = []
            for message in db.execute(
                "SELECT message_id, seq, role, content, created_at, metadata FROM messages "
                "WHERE session_id = ? ORDER BY seq",
                (session_id,),
            ):
                entry = dict(message)
                entry["metadata"] = _loads(entry.get("metadata"))
                messages.append(entry)
            session["messages"] = messages
        return session

    def rename_session(self, session_id: str, title: str | None) -> None:
        self._write(
            "UPDATE sessions SET title = ?, updated_at = ? WHERE session_id = ?",
            (title, _now(), session_id),
        )

    def update_session(
        self,
        session_id: str,
        *,
        title: str | None | object = ...,
        agent_id: str | object = ...,
        model_id: str | None | object = ...,
        pinned: bool | object = ...,
    ) -> None:
        """Update the provided conversation fields without touching the others."""
        fields: list[str] = []
        params: list[Any] = []
        if title is not ...:
            fields.append("title = ?")
            params.append(title)
        if agent_id is not ...:
            fields.append("agent_id = ?")
            params.append(agent_id)
        if model_id is not ...:
            fields.append("model_id = ?")
            params.append(model_id)
        if pinned is not ...:
            fields.append("pinned = ?")
            params.append(1 if pinned else 0)
        if not fields:
            return
        fields.append("updated_at = ?")
        params.append(_now())
        params.append(session_id)
        self._write(f"UPDATE sessions SET {', '.join(fields)} WHERE session_id = ?", tuple(params))

    def delete_session(self, session_id: str) -> None:
        # ON DELETE CASCADE removes the messages with it (P-7).
        self._write("DELETE FROM sessions WHERE session_id = ?", (session_id,))

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        metadata: dict[str, Any] | None = None,
        touch: bool = True,
    ) -> dict[str, Any]:
        message_id = _new_id()
        now = _now()
        with closing(self._open()) as db:
            try:
                db.execute("BEGIN")
                if db.execute(
                    "SELECT 1 FROM sessions WHERE session_id = ?", (session_id,)
                ).fetchone() is None:
                    db.execute("ROLLBACK")
                    raise KeyError(session_id)
                # MAX(seq) inside the write transaction keeps concurrent appends ordered (P-5).
                seq = int(
                    db.execute(
                        "SELECT COALESCE(MAX(seq), 0) + 1 FROM messages WHERE session_id = ?",
                        (session_id,),
                    ).fetchone()[0]
                )
                db.execute(
                    "INSERT INTO messages (message_id, session_id, seq, role, content, created_at, "
                    "metadata) VALUES (?,?,?,?,?,?,?)",
                    (message_id, session_id, seq, role, content, now, _dumps(metadata)),
                )
                if touch:
                    db.execute(
                        "UPDATE sessions SET updated_at = ? WHERE session_id = ?",
                        (now, session_id),
                    )
                db.execute("COMMIT")
            except sqlite3.Error as exc:
                db.execute("ROLLBACK")
                raise StoreError(f"cannot store the message: {type(exc).__name__}") from None
        return {
            "message_id": message_id,
            "seq": seq,
            "role": role,
            "content": content,
            "created_at": now,
            "metadata": metadata,
        }

    # ---------------------------------------------------------------- long-term memory
    def list_memories(self, limit: int = 500) -> list[dict[str, Any]]:
        with closing(self._open()) as db:
            rows = db.execute(
                "SELECT * FROM memories ORDER BY pinned DESC, updated_at DESC LIMIT ?",
                (max(1, min(limit, 5000)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_memory(self, memory_id: str) -> dict[str, Any] | None:
        with closing(self._open()) as db:
            row = db.execute("SELECT * FROM memories WHERE memory_id = ?", (memory_id,)).fetchone()
        return None if row is None else dict(row)

    def add_memory(
        self,
        content: str,
        *,
        category: str = "fact",
        pinned: bool = False,
        source: str = "manual",
    ) -> dict[str, Any]:
        memory_id = _new_id()
        now = _now()
        self._write(
            "INSERT INTO memories (memory_id, content, category, pinned, source, created_at, "
            "updated_at) VALUES (?,?,?,?,?,?,?)",
            (memory_id, content, category, 1 if pinned else 0, source, now, now),
        )
        return {
            "memory_id": memory_id,
            "content": content,
            "category": category,
            "pinned": 1 if pinned else 0,
            "source": source,
            "created_at": now,
            "updated_at": now,
        }

    def update_memory(
        self,
        memory_id: str,
        *,
        content: str | object = ...,
        category: str | object = ...,
        pinned: bool | object = ...,
    ) -> dict[str, Any] | None:
        fields: list[str] = []
        params: list[Any] = []
        if content is not ...:
            fields.append("content = ?")
            params.append(content)
        if category is not ...:
            fields.append("category = ?")
            params.append(category)
        if pinned is not ...:
            fields.append("pinned = ?")
            params.append(1 if pinned else 0)
        if fields:
            fields.append("updated_at = ?")
            params.extend([_now(), memory_id])
            self._write(f"UPDATE memories SET {', '.join(fields)} WHERE memory_id = ?", tuple(params))
        return self.get_memory(memory_id)

    def delete_memory(self, memory_id: str) -> bool:
        with closing(self._open()) as db:
            row = db.execute("DELETE FROM memories WHERE memory_id = ?", (memory_id,))
        return row.rowcount > 0

    def clear_memories(self) -> int:
        with closing(self._open()) as db:
            row = db.execute("DELETE FROM memories")
        return row.rowcount

    # ---------------------------------------------------------------- knowledge base
    def create_doc(
        self,
        title: str,
        *,
        source: str = "manual",
        mime: str | None = None,
        chunks: list[str],
    ) -> dict[str, Any]:
        doc_id = _new_id()
        now = _now()
        chars = sum(len(chunk) for chunk in chunks)
        with closing(self._open()) as db:
            try:
                db.execute("BEGIN")
                db.execute(
                    "INSERT INTO knowledge_docs (doc_id, title, source, mime, chars, chunks, "
                    "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                    (doc_id, title, source, mime, chars, len(chunks), now, now),
                )
                for seq, chunk in enumerate(chunks, start=1):
                    db.execute(
                        "INSERT INTO knowledge_chunks (chunk_id, doc_id, seq, content) "
                        "VALUES (?,?,?,?)",
                        (_new_id(), doc_id, seq, chunk),
                    )
                db.execute("COMMIT")
            except sqlite3.Error as exc:
                db.execute("ROLLBACK")
                raise StoreError(f"cannot store the document: {type(exc).__name__}") from None
        return {
            "doc_id": doc_id,
            "title": title,
            "source": source,
            "mime": mime,
            "chars": chars,
            "chunks": len(chunks),
            "created_at": now,
            "updated_at": now,
        }

    def list_docs(self) -> list[dict[str, Any]]:
        with closing(self._open()) as db:
            rows = db.execute(
                "SELECT * FROM knowledge_docs ORDER BY updated_at DESC, doc_id"
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_doc(self, doc_id: str) -> bool:
        with closing(self._open()) as db:
            row = db.execute("DELETE FROM knowledge_docs WHERE doc_id = ?", (doc_id,))
        return row.rowcount > 0

    def list_chunks(self) -> list[dict[str, Any]]:
        with closing(self._open()) as db:
            rows = db.execute(
                "SELECT c.chunk_id, c.doc_id, c.seq, c.content, d.title, d.source "
                "FROM knowledge_chunks c JOIN knowledge_docs d ON d.doc_id = c.doc_id "
                "ORDER BY d.created_at, c.seq"
            ).fetchall()
        return [dict(row) for row in rows]

    # ---------------------------------------------------------------- custom agents
    def list_custom_agents(self) -> list[dict[str, Any]]:
        with closing(self._open()) as db:
            rows = db.execute(
                "SELECT * FROM custom_agents ORDER BY created_at, agent_id"
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            entry = dict(row)
            entry["tools"] = _loads(entry.get("tools")) or []
            result.append(entry)
        return result

    def get_custom_agent(self, agent_id: str) -> dict[str, Any] | None:
        with closing(self._open()) as db:
            row = db.execute(
                "SELECT * FROM custom_agents WHERE agent_id = ?", (agent_id,)
            ).fetchone()
        if row is None:
            return None
        entry = dict(row)
        entry["tools"] = _loads(entry.get("tools")) or []
        return entry

    def add_custom_agent(
        self,
        *,
        name: str,
        tagline: str,
        system_prompt: str,
        tools: list[str],
        icon: str,
        accent: str,
        temperature: float | None,
    ) -> dict[str, Any]:
        agent_id = "custom-" + _new_id()[:12]
        now = _now()
        self._write(
            "INSERT INTO custom_agents (agent_id, name, tagline, system_prompt, tools, icon, "
            "accent, temperature, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                agent_id,
                name,
                tagline,
                system_prompt,
                _dumps(tools),
                icon,
                accent,
                temperature,
                now,
                now,
            ),
        )
        agent = self.get_custom_agent(agent_id)
        if agent is None:  # pragma: no cover - write just succeeded
            raise StoreError("cannot store the agent")
        return agent

    def update_custom_agent(
        self,
        agent_id: str,
        *,
        name: str | object = ...,
        tagline: str | object = ...,
        system_prompt: str | object = ...,
        tools: list[str] | object = ...,
        icon: str | object = ...,
        accent: str | object = ...,
        temperature: float | None | object = ...,
    ) -> dict[str, Any] | None:
        if self.get_custom_agent(agent_id) is None:
            return None
        fields: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("name", name),
            ("tagline", tagline),
            ("system_prompt", system_prompt),
            ("icon", icon),
            ("accent", accent),
            ("temperature", temperature),
        ):
            if value is not ...:
                fields.append(f"{column} = ?")
                params.append(value)
        if tools is not ...:
            fields.append("tools = ?")
            params.append(_dumps(tools))
        if fields:
            fields.append("updated_at = ?")
            params.extend([_now(), agent_id])
            self._write(
                f"UPDATE custom_agents SET {', '.join(fields)} WHERE agent_id = ?", tuple(params)
            )
        return self.get_custom_agent(agent_id)

    def delete_custom_agent(self, agent_id: str) -> bool:
        with closing(self._open()) as db:
            row = db.execute("DELETE FROM custom_agents WHERE agent_id = ?", (agent_id,))
        return row.rowcount > 0

    # ---------------------------------------------------------------- scheduled tasks
    @staticmethod
    def _task(row: sqlite3.Row) -> dict[str, Any]:
        entry = dict(row)
        entry["enabled"] = bool(entry.get("enabled"))
        return entry

    def list_tasks(self) -> list[dict[str, Any]]:
        with closing(self._open()) as db:
            rows = db.execute(
                "SELECT * FROM scheduled_tasks ORDER BY created_at DESC, task_id"
            ).fetchall()
        return [self._task(row) for row in rows]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with closing(self._open()) as db:
            row = db.execute(
                "SELECT * FROM scheduled_tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        return None if row is None else self._task(row)

    def add_task(
        self,
        *,
        title: str,
        prompt: str,
        agent_id: str,
        model_id: str | None,
        schedule_type: str,
        schedule_at: str | None,
        every_minutes: int | None,
        time_of_day: str | None,
        next_run_at: str | None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        task_id = "task-" + _new_id()[:12]
        now = _now()
        self._write(
            "INSERT INTO scheduled_tasks (task_id, title, prompt, agent_id, model_id, "
            "schedule_type, schedule_at, every_minutes, time_of_day, enabled, created_at, "
            "updated_at, next_run_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                task_id,
                title,
                prompt,
                agent_id,
                model_id,
                schedule_type,
                schedule_at,
                every_minutes,
                time_of_day,
                1 if enabled else 0,
                now,
                now,
                next_run_at,
            ),
        )
        task = self.get_task(task_id)
        if task is None:  # pragma: no cover
            raise StoreError("cannot store the task")
        return task

    def update_task(self, task_id: str, values: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {
            "title",
            "prompt",
            "agent_id",
            "model_id",
            "schedule_type",
            "schedule_at",
            "every_minutes",
            "time_of_day",
            "enabled",
            "next_run_at",
            "last_run_at",
            "last_status",
            "last_result",
            "run_count",
        }
        fields: list[str] = []
        params: list[Any] = []
        for key, value in values.items():
            if key not in allowed:
                raise StoreError("task field is not editable")
            fields.append(f"{key} = ?")
            params.append(1 if key == "enabled" and bool(value) else (0 if key == "enabled" else value))
        if fields:
            fields.append("updated_at = ?")
            params.extend([_now(), task_id])
            self._write(
                f"UPDATE scheduled_tasks SET {', '.join(fields)} WHERE task_id = ?", tuple(params)
            )
        return self.get_task(task_id)

    def delete_task(self, task_id: str) -> bool:
        with closing(self._open()) as db:
            row = db.execute("DELETE FROM scheduled_tasks WHERE task_id = ?", (task_id,))
        return row.rowcount > 0

    def due_tasks(self, now_iso: str) -> list[dict[str, Any]]:
        with closing(self._open()) as db:
            rows = db.execute(
                "SELECT * FROM scheduled_tasks WHERE enabled = 1 AND next_run_at IS NOT NULL "
                "AND next_run_at <= ? ORDER BY next_run_at LIMIT 20",
                (now_iso,),
            ).fetchall()
        return [self._task(row) for row in rows]

    # ---------------------------------------------------------------- cockpit stats
    def stats(self) -> dict[str, int]:
        with closing(self._open()) as db:
            counts = {
                "conversations": "SELECT COUNT(*) FROM sessions",
                "messages": "SELECT COUNT(*) FROM messages",
                "memories": "SELECT COUNT(*) FROM memories",
                "documents": "SELECT COUNT(*) FROM knowledge_docs",
                "chunks": "SELECT COUNT(*) FROM knowledge_chunks",
                "tasks": "SELECT COUNT(*) FROM scheduled_tasks",
                "custom_agents": "SELECT COUNT(*) FROM custom_agents",
            }
            return {key: int(db.execute(sql).fetchone()[0]) for key, sql in counts.items()}

    # ---------------------------------------------------------------- retention (P-8)
    def evict(self, run_days: float, message_days: float, session_days: float) -> int:
        """Delete old runs, old messages and empty old conversations. Returns rows removed."""
        removed = 0
        with closing(self._open()) as db:
            try:
                db.execute("BEGIN")
                removed += db.execute(
                    "DELETE FROM runs WHERE created_at < ? AND state IN (" + _TERMINAL + ")",
                    (utc_cutoff(run_days),),
                ).rowcount
                removed += db.execute(
                    "DELETE FROM messages WHERE created_at < ?", (utc_cutoff(message_days),)
                ).rowcount
                removed += db.execute(
                    "DELETE FROM sessions WHERE created_at < ? AND title IS NULL AND "
                    "NOT EXISTS (SELECT 1 FROM messages m WHERE m.session_id = sessions.session_id)",
                    (utc_cutoff(session_days),),
                ).rowcount
                db.execute("COMMIT")
            except sqlite3.Error as exc:
                db.execute("ROLLBACK")
                raise StoreError(f"retention failed: {type(exc).__name__}") from None
        return removed

    # ---------------------------------------------------------------- helpers
    def close(self) -> None:
        """Release the reserved connection of an in-memory store."""
        if self._keep is not None:
            self._keep.close()
            self._keep = None

    def _open(self) -> sqlite3.Connection:
        if self._keep is not None:
            return _connect_uri(self.path)  # another handle on the shared in-memory database
        return _connect(self.path, wal=True)

    def _write(self, sql: str, params: tuple[Any, ...]) -> None:
        try:
            with closing(self._open()) as db:
                db.execute(sql, params)
        except sqlite3.Error as exc:
            raise StoreError(f"storage write failed: {type(exc).__name__}") from None


def _mark_failed(db: sqlite3.Connection, version: int) -> None:
    try:
        db.execute(
            "INSERT INTO failed_migrations (version, failed_at) VALUES (?, ?)", (version, _now())
        )
    except sqlite3.Error:  # pragma: no cover - the marker is best effort
        pass


def _record(row: sqlite3.Row) -> RunRecord:
    return RunRecord(
        run_id=row["run_id"],
        correlation_id=row["correlation_id"],
        request_fingerprint=row["request_fingerprint"],
        provider_id=row["provider_id"],
        model_id=row["model_id"],
        state=row["state"],
        created_at=row["created_at"],
        started_at=row["started_at"],
        ended_at=row["ended_at"],
        result=_loads(row["result"]),
        error=_loads(row["error"]),
        events=_loads(row["events"]) or [],
    )


def _dumps(value: Any) -> str | None:
    return None if value is None else json.dumps(value)


def _loads(value: str | None) -> Any:
    return None if value is None else json.loads(value)


def _new_id() -> str:
    return uuid4().hex


__all__ = ["MAX_STORED_EVENTS", "RunRecord", "SqliteStore", "StoreError", "utc_cutoff"]
