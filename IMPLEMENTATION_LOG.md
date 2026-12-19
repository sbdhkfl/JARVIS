# Implementation log

## 2026-12-17 — v0.0.1 desktop app build

- Native PySide6 desktop shell (Home/Chat/Memory/Settings) with in-process loopback backend.
- Provider setup for NVIDIA, Gemini, Ollama, LM Studio and custom OpenAI-compatible endpoints.
- Voice push-to-talk, text-to-speech, screen capture vision attachments, permission-gated skills and MCP stdio tools.
- Packaged Windows onedir app, portable ZIP and native no-temp installer built from `scripts/build_installer.py`.
- Test suite: 292 passing (`pytest`), Ruff and mypy clean.
- Packaged app smoke-tested: server mode `/api/v1/health` 200 and desktop mode local backend ready with SQLite created.
