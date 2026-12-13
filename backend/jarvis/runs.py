"""Run lifecycle, per docs/api/v1.md, persisted in SQLite (T-102).

A run is one provider call executed as an asyncio task. Live state is in memory (it needs
asyncio primitives); every state change is also written to the store, so runs and their events
survive a restart. A run interrupted by a restart cannot still be executing, so it is closed as
`failed`/`interrupted` on startup. Terminal states are immutable, and every run carries the same
safe error vocabulary as the API.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from .providers.base import ChatRequest, ChatResponse, Message, Provider, ProviderError
from .storage import RunRecord, SqliteStore, StoreError

RunState = Literal["queued", "running", "succeeded", "failed", "cancelled", "timed_out"]
TERMINAL_STATES = frozenset({"succeeded", "failed", "cancelled", "timed_out"})
IDEMPOTENCY_KEY_LENGTH = (8, 128)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _now_monotonic() -> float:
    return asyncio.get_running_loop().time()


class RunError(ValueError):
    """A run could not be created. Message is safe to surface."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass
class Run:
    run_id: str
    correlation_id: str
    request_fingerprint: str = ""
    provider_id: str | None = None
    model_id: str | None = None
    state: RunState = "queued"
    created_at: str = field(default_factory=_now)
    started_at: str | None = None
    ended_at: str | None = None
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    task: asyncio.Task[None] | None = field(default=None, repr=False)
    _changed: asyncio.Event = field(default_factory=asyncio.Event, repr=False)

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL_STATES

    def emit(self, event_type: str, data: dict[str, Any]) -> None:
        self.events.append(
            {
                "schema_version": 1,
                "event_id": uuid4().hex,
                "run_id": self.run_id,
                "correlation_id": self.correlation_id,
                "occurred_at": _now(),
                "type": event_type,
                "data": data,
            }
        )
        changed, self._changed = self._changed, asyncio.Event()
        changed.set()

    async def wait_for_event(self, index: int, timeout: float) -> dict[str, Any] | None:
        """Return event `index`, waiting for it to exist. None means 'still nothing'."""
        while index >= len(self.events):
            changed = self._changed
            try:
                await asyncio.wait_for(changed.wait(), timeout)
            except TimeoutError:
                return None
        return self.events[index]


class RunStore:
    def __init__(self, store: SqliteStore) -> None:
        self._db = store
        self._runs: dict[str, Run] = {}
        # Text streamed before a failure, kept for the run's error payload (S-5).
        self.partials: dict[str, str] = {}

    def get(self, run_id: str) -> Run:
        run = self._runs.get(run_id)
        if run is not None:
            return run
        record = self._db.load_run(run_id)
        if record is None:
            raise RunError("not_found", f"unknown run: {run_id}", 404)
        # Read-only echo of a run from an earlier process: its task is gone, its state is final.
        return _run_from_record(record)

    def start(
        self,
        *,
        idempotency_key: str,
        request_fingerprint: str,
        provider: Provider,
        model_id: str,
        messages: list[Message],
        temperature: float | None,
        max_output_tokens: int | None,
        correlation_id: str,
        timeout: float,
        stream: bool = False,
    ) -> tuple[Run, bool]:
        """Create and schedule a run. Returns (run, created); replays return the first run.

        The persisted row (UNIQUE idempotency_key) is the commit point: a replay after a restart
        finds the earlier run, and a run left unfinished by a crash is replayed as `failed`.
        """
        replay = self._db.find_idempotent_run(idempotency_key)
        if replay is not None:
            if replay.request_fingerprint != request_fingerprint:
                raise RunError(
                    "invalid_request",
                    "Idempotency-Key was already used for a different request",
                    409,
                )
            run = self._runs.get(replay.run_id) or _run_from_record(replay)
            if not run.terminal and run.task is None:
                # Only a previous process could have left it unfinished.
                run.state = "failed"
                run.error = {
                    "code": "interrupted",
                    "message": "run was interrupted by a restart",
                    "retryable": True,
                }
            return run, False

        run = Run(
            run_id=uuid4().hex,
            correlation_id=correlation_id,
            request_fingerprint=request_fingerprint,
            provider_id=provider.name,
            model_id=model_id,
        )
        self._runs[run.run_id] = run
        if self._db.claim_idempotency_key(idempotency_key, run.run_id) is not None:
            # Lost an exclusive race to a request with the same key; replay its outcome.
            del self._runs[run.run_id]
            return self.start(
                idempotency_key=idempotency_key,
                request_fingerprint=request_fingerprint,
                provider=provider,
                model_id=model_id,
                messages=messages,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
                correlation_id=correlation_id,
                timeout=timeout,
                stream=stream,
            )
        run.emit("run.started", {"state": "queued"})
        self._persist(run)
        run.task = asyncio.create_task(
            self._execute(
                run, provider, model_id, messages, temperature, max_output_tokens, timeout, stream
            )
        )
        return run, True

    def _persist(self, run: Run) -> None:
        # Storage must not decide the fate of a live run: log, and surface it in /health (K-25).
        try:
            self._db.save_run(run)
        except StoreError as exc:
            logging.getLogger(__name__).error("run %s was not persisted: %s", run.run_id, exc)

    def recover(self) -> int:
        """Close runs a previous process left unfinished. Returns how many were closed."""
        closed = 0
        for record in self._db.unfinished_runs():
            run = _run_from_record(record)
            run.state = "failed"
            run.started_at = run.started_at or run.created_at
            run.ended_at = _now()
            run.error = {
                "code": "interrupted",
                "message": "run was interrupted by a restart",
                "retryable": True,
            }
            run.emit("run.failed", run.error)
            self._persist(run)
            # Release the key too: an interrupted run is a clean failure, so a retry may reuse
            # its Idempotency-Key instead of being answered with a corpse.
            self._db.release_claim(run.run_id)
            closed += 1
        return closed

    async def _execute(
        self,
        run: Run,
        provider: Provider,
        model_id: str,
        messages: list[Message],
        temperature: float | None,
        max_output_tokens: int | None,
        timeout: float,
        stream: bool = False,
    ) -> None:
        run.state = "running"
        run.started_at = _now()
        request = ChatRequest(
            model=model_id,
            messages=messages,
            temperature=temperature,
            max_tokens=max_output_tokens,
        )
        try:
            if stream:
                content, usage = await self._stream(run, provider, request, timeout)
                response = ChatResponse(
                    provider=provider.name, model=model_id, content=content, usage=usage
                )
            else:
                # The adapter has its own timeout; this is the backstop for a hung call.
                response = await asyncio.wait_for(provider.chat(request), timeout=timeout + 5)
        except asyncio.CancelledError:
            self._finish(run, "cancelled", error={"code": "cancelled", "message": "run cancelled", "retryable": False})
            raise
        except TimeoutError:
            self._finish(
                run,
                "timed_out",
                error=self._failure(run, "timed_out", "provider call timed out", True, stream),
            )
            return
        except ProviderError as exc:
            code = exc.code if exc.code in {"provider_unavailable", "timed_out", "rate_limited"} else "provider_unavailable"
            self._finish(
                run,
                "timed_out" if code == "timed_out" else "failed",
                error=self._failure(run, code, "provider request failed", exc.retryable, stream),
            )
            return
        except Exception as exc:  # noqa: BLE001 - isolate arbitrary provider adapter failures
            # An adapter that breaks its contract must not leave the run stuck in "running".
            # Log the type only: the exception text may contain prompt or upstream data.
            logging.getLogger(__name__).warning(
                "run %s failed unexpectedly (%s)", run.run_id, type(exc).__name__
            )
            self._finish(
                run,
                "failed",
                error=self._failure(run, "provider_unavailable", "provider request failed", False, stream),
            )
            return

        result = {
            "content": response.content,
            "model_id": response.model,
            "provider_id": response.provider,
            "usage": response.usage,
        }
        self._finish(run, "succeeded", result=result)

    def _failure(
        self, run: Run, code: str, message: str, retryable: bool, stream: bool
    ) -> dict[str, Any]:
        """Error payload; a failed stream also returns the part the user already saw (S-5)."""
        error: dict[str, Any] = {"code": code, "message": message, "retryable": retryable}
        partial = self.partials.pop(run.run_id, "") if stream else ""
        if partial:
            error["partial_content"] = partial
        return error

    async def _stream(
        self, run: Run, provider: Provider, request: ChatRequest, timeout: float
    ) -> tuple[str, dict[str, int]]:
        """Emit one run.delta per provider chunk; return the full text and final usage."""
        parts: list[str] = []
        usage: dict[str, int] = {}
        model = request.model
        try:
            # Streams are long, so the backstop applies between chunks: a vendor that trickles
            # tokens must not be cut off by a total-duration deadline (the adapter owns its own).
            async with asyncio.timeout(timeout) as deadline:
                async for event in provider.stream_chat(request):
                    deadline.reschedule(_now_monotonic() + timeout)
                    if event.delta:
                        parts.append(event.delta)
                        self.partials[run.run_id] = "".join(parts)  # kept if the stream dies
                        run.emit("run.delta", {"delta": event.delta})
                    if event.usage:
                        usage = event.usage
                    if event.model:
                        model = event.model
        finally:
            # A finished stream has no partial text left to report.
            if usage or model != request.model:
                self.partials.pop(run.run_id, None)
        return "".join(parts), usage

    def _finish(
        self,
        run: Run,
        state: RunState,
        *,
        result: dict[str, Any] | None = None,
        error: dict[str, Any] | None = None,
    ) -> None:
        if run.state in TERMINAL_STATES:
            return
        run.state = state
        run.ended_at = _now()
        run.result = result
        run.error = error
        if state == "succeeded":
            run.emit("run.completed", result or {})
        elif state == "cancelled":
            run.emit("run.cancelled", {})
        else:
            run.emit("run.failed", error or {})
        self._persist(run)

    async def cancel(self, run_id: str) -> Run:
        run = self.get(run_id)
        if run.state in TERMINAL_STATES:
            return run
        if run.task is not None:
            run.task.cancel()
        self._finish(run, "cancelled", error={"code": "cancelled", "message": "run cancelled", "retryable": False})
        return run


def _run_from_record(record: RunRecord) -> Run:
    return Run(
        run_id=record.run_id,
        correlation_id=record.correlation_id,
        request_fingerprint=record.request_fingerprint,
        provider_id=record.provider_id,
        model_id=record.model_id,
        state=record.state,  # type: ignore[arg-type]  # stored from a RunState
        created_at=record.created_at,
        started_at=record.started_at,
        ended_at=record.ended_at,
        result=record.result,
        error=record.error,
        events=list(record.events),
    )


__all__ = ["TERMINAL_STATES", "Run", "RunError", "RunStore"]
