"""Automations: schedules for recurring JARVIS briefings, digests and monitor tasks.

Tasks are plain rows in SQLite; the scheduler wakes on a short interval (and immediately after
any task is created/updated through the API), runs due tasks through the normal assistant
pipeline with tools auto-approved for that unattended run, and records the outcome on the task.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from .assistant import AssistantError, AssistantRequest, AssistantService
from .storage import SqliteStore

log = logging.getLogger("jarvis.automation")

SCHEDULE_TYPES = ("once", "interval", "daily")
MAX_EVERY_MINUTES = 7 * 24 * 60
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class ScheduleError(ValueError):
    """Invalid automation schedule description."""


def iso_now() -> str:
    return datetime.now(UTC).isoformat()


def parse_iso(value: str) -> datetime:
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    parsed = datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _next_daily(time_of_day: str, after: datetime) -> datetime:
    local_after = after.astimezone()
    hour, minute = (int(part) for part in time_of_day.split(":"))
    candidate = local_after.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= local_after:
        candidate = candidate + timedelta(days=1)
    return candidate.astimezone(UTC)


def compute_next_run(
    *,
    schedule_type: str,
    schedule_at: str | None,
    every_minutes: int | None,
    time_of_day: str | None,
    after: datetime,
) -> str | None:
    """Next run after `after` (UTC ISO), or None when a one-shot schedule is finished."""
    if schedule_type == "once":
        if not schedule_at:
            return None
        try:
            moment = parse_iso(schedule_at)
        except ValueError:
            return None
        return moment.isoformat() if moment > after else None
    if schedule_type == "interval":
        if not every_minutes or every_minutes < 1:
            return None
        return (after + timedelta(minutes=int(every_minutes))).isoformat()
    if schedule_type == "daily":
        if not time_of_day or not _TIME_RE.match(time_of_day):
            return None
        return _next_daily(time_of_day, after).isoformat()
    return None


def validate_schedule(
    *,
    schedule_type: str,
    schedule_at: str | None = None,
    every_minutes: int | None = None,
    time_of_day: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate a schedule and return the fields to store (including next_run_at)."""
    reference = now or datetime.now(UTC)
    if schedule_type not in SCHEDULE_TYPES:
        raise ScheduleError("schedule_type must be one of: once, interval, daily")
    if schedule_type == "once":
        if not schedule_at or not str(schedule_at).strip():
            raise ScheduleError("schedule_at is required for a one-time task")
        try:
            moment = parse_iso(str(schedule_at))
        except ValueError as exc:
            raise ScheduleError("schedule_at must be an ISO 8601 date-time") from exc
        if moment <= reference:
            raise ScheduleError("schedule_at must be in the future")
        return {
            "schedule_type": "once",
            "schedule_at": moment.isoformat(),
            "every_minutes": None,
            "time_of_day": None,
            "next_run_at": moment.isoformat(),
        }
    if schedule_type == "interval":
        if every_minutes is None:
            raise ScheduleError("every_minutes is required for an interval task")
        if isinstance(every_minutes, bool) or not isinstance(every_minutes, int):
            raise ScheduleError("every_minutes must be a whole number of minutes")
        if not 1 <= every_minutes <= MAX_EVERY_MINUTES:
            raise ScheduleError(f"every_minutes must be between 1 and {MAX_EVERY_MINUTES}")
        return {
            "schedule_type": "interval",
            "schedule_at": None,
            "every_minutes": every_minutes,
            "time_of_day": None,
            "next_run_at": (reference + timedelta(minutes=every_minutes)).isoformat(),
        }
    if not time_of_day or not _TIME_RE.match(str(time_of_day).strip()):
        raise ScheduleError("time_of_day must use 24-hour HH:MM format")
    normalized = str(time_of_day).strip()
    hour, minute = normalized.split(":")
    normalized = f"{int(hour):02d}:{int(minute):02d}"
    return {
        "schedule_type": "daily",
        "schedule_at": None,
        "every_minutes": None,
        "time_of_day": normalized,
        "next_run_at": _next_daily(normalized, reference).isoformat(),
    }


class TaskScheduler:
    def __init__(
        self,
        *,
        storage: SqliteStore,
        assistant: AssistantService,
        interval: float = 20.0,
        enabled: bool = True,
    ) -> None:
        self.storage = storage
        self.assistant = assistant
        self.interval = max(1.0, interval)
        self.enabled = enabled
        self._loop_task: asyncio.Task[None] | None = None
        # Events are created per start() so an app object can be reused across fresh event loops
        # (each test client / server restart gets its own loop).
        self._stop: asyncio.Event | None = None
        self._wake: asyncio.Event | None = None
        self._running: set[str] = set()

    def is_running(self, task_id: str) -> bool:
        return task_id in self._running

    def is_started(self) -> bool:
        return self._loop_task is not None and not self._loop_task.done()

    def start(self) -> None:
        if not self.enabled:
            return
        if self._loop_task is not None and not self._loop_task.done():
            return
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        self._loop_task = asyncio.create_task(self._loop(), name="jarvis-scheduler")

    async def stop(self) -> None:
        task = self._loop_task
        self._loop_task = None
        if task is None:
            return
        if self._stop is not None:
            self._stop.set()
        if self._wake is not None:
            self._wake.set()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        self._stop = None
        self._wake = None

    def wake(self) -> None:
        if self._wake is not None:
            self._wake.set()

    async def _sleep(self) -> None:
        wake = self._wake
        if wake is None:
            return
        wake.clear()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(wake.wait(), timeout=self.interval)

    async def _loop(self) -> None:
        stop = self._stop
        if stop is None:
            return
        while not stop.is_set():
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - keep the scheduler alive
                log.warning("scheduler tick failed (%s)", type(exc).__name__)
            if stop.is_set():
                break
            await self._sleep()

    async def tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Run every task that is due at `now` (defaults to the current time)."""
        reference = now or datetime.now(UTC)
        due = self.storage.due_tasks(reference.isoformat())
        results: list[dict[str, Any]] = []
        for task in due:
            if task["task_id"] in self._running:
                continue
            results.append(await self.run_task(task))
        return results

    async def run_task(self, task: dict[str, Any]) -> dict[str, Any]:
        task_id = str(task["task_id"])
        if task_id in self._running:
            return {"task": task, "status": "skipped", "result": "already running"}
        self._running.add(task_id)
        started = datetime.now(UTC)
        session_id: str | None = None
        status = "ok"
        result_text = ""
        try:
            agent_id = str(task.get("agent_id") or "jarvis")
            session_id = self.storage.create_session(
                f"⚡ {task['title']}"[:120],
                agent_id=agent_id,
                model_id=task.get("model_id"),
            )
            request = AssistantRequest(
                conversation_id=session_id,
                message=str(task["prompt"]),
                agent_id=agent_id,
                model_id=task.get("model_id"),
                tools=True,
                approval_mode="auto",
                use_memory=True,
                use_knowledge=True,
                stream=False,
            )
            final = await self.assistant.complete(request)
            message = final.get("message") or {}
            result_text = str(message.get("content") or "").strip()
            if not result_text:
                status = "error"
                result_text = "the assistant returned an empty result"
        except AssistantError as exc:
            status = "error"
            result_text = exc.message
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("task %s failed (%s)", task_id, type(exc).__name__)
            status = "error"
            result_text = f"automation failed ({type(exc).__name__})"
        finally:
            self._running.discard(task_id)

        after = datetime.now(UTC)
        next_run_at = compute_next_run(
            schedule_type=str(task.get("schedule_type") or "once"),
            schedule_at=task.get("schedule_at"),
            every_minutes=task.get("every_minutes"),
            time_of_day=task.get("time_of_day"),
            after=after,
        )
        updated = self.storage.update_task(
            task_id,
            {
                "next_run_at": next_run_at,
                "last_run_at": after.isoformat(),
                "last_status": status,
                "last_result": result_text[:4000],
                "run_count": int(task.get("run_count") or 0) + 1,
            },
        )
        return {
            "task": updated or task,
            "status": status,
            "conversation_id": session_id,
            "result": result_text[:4000],
            "started_at": started.isoformat(),
            "finished_at": after.isoformat(),
        }


__all__ = [
    "SCHEDULE_TYPES",
    "ScheduleError",
    "TaskScheduler",
    "compute_next_run",
    "iso_now",
    "parse_iso",
    "validate_schedule",
]
