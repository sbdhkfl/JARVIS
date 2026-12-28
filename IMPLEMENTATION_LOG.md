# Implementation log

## 2026-12-28 — v2.0.0 Mark VII cockpit release

- Agentic assistant orchestrator (`assistant.py`): SSE streaming with 14 typed events, tool loop
  (max 5 steps), approvals (ask/auto, remember, timeout), cancellation, memory capture, RAG
  context, persistence of tool trace/sources/memories/usage with each assistant message.
- Tools (`tools.py`): 11 built-in tools with JSON-schema arguments, risk tiers, SSRF guards,
  path-confined workspace access and `run_python` (temp dir, `-I`, 10 s timeout).
- Agents (`agents.py`): 7 built-in specialists + custom agent CRUD.
- Knowledge (`knowledge.py`): paragraph-aware chunking + BM25 ranking with `[K#]` citations.
- Memory Vault: categories, pinning, search, deterministic "Remember that…" capture.
- Automations (`automation.py`): once/interval/daily scheduler with run-now and status tracking.
- Artifacts: workspace list/read/delete API with traversal protection.
- Export (`export.py`), stats, tools and probe endpoints; storage migration 2 (additive).
- Mark VII cockpit rebuilt as a single self-contained `web/index.html` (~324 KB): Command
  Center, Conversations (compare, approvals, trace, citations, deep links), Agents + builder,
  Knowledge, Memory Vault, Automations + builder, Artifacts + preview, Settings (providers,
  probe, tools, health, exports), command palette (Ctrl+K), auth lock screen, responsive drawers.
- Version bumped to 2.0.0 across package, pyproject, desktop shell and installer entry.
- Docs: README, CHANGELOG, docs/api/v1.md, docs/BENCHMARK.md (17 projects researched, 10-peer
  matrix), docs/architecture/mark-vii.md, docs/screenshots/ (30 captures), V2_TEST_REPORT.md.
- Desktop app: `JARVIS.exe` now runs the Mark VII cockpit in a chromeless Edge/Chrome app window
  (`--app`, per-run bearer token, `#token=` handoff consumed and scrubbed by the cockpit);
  `python -m jarvis --app` for source runs; reactor icon + Windows version resource in
  `packaging/`; versioned `JARVIS-Setup-2.0.0.exe` / `JARVIS-Portable-2.0.0.zip` built with
  `scripts/build_installer.py` and attached to the GitHub release.
- CI follow-ups: cross-platform fixes for the desktop skills gate and Hypothesis property tests
  (all 13 CI jobs green on Linux, macOS and Windows).
- Verification: ruff clean, mypy clean (36 files), 344 tests passing, headless Chrome UI run
  with zero console errors across desktop/tablet/mobile, live approval + compare + auth flows;
  packaged exe + installer built, silent-installed, launched and token handoff verified.

## 2026-12-17 — v0.0.1 desktop app build

- Native PySide6 desktop shell (Home/Chat/Memory/Settings) with in-process loopback backend.
- Provider setup for NVIDIA, Gemini, Ollama, LM Studio and custom OpenAI-compatible endpoints.
- Voice push-to-talk, text-to-speech, screen capture vision attachments, permission-gated skills and MCP stdio tools.
- Packaged Windows onedir app, portable ZIP and native no-temp installer built from `scripts/build_installer.py`.
- Test suite: 292 passing (`pytest`), Ruff and mypy clean.
- Packaged app smoke-tested: server mode `/api/v1/health` 200 and desktop mode local backend ready with SQLite created.
