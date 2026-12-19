from __future__ import annotations

import subprocess

from jarvis.desktop import voice


def test_synthesize_speech_success(monkeypatch) -> None:
    calls: dict = {}

    def fake_run(cmd, **kwargs):
        calls["cmd"] = cmd
        calls["input"] = kwargs.get("input")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(voice.subprocess, "run", fake_run)
    ok, message = voice.synthesize_speech("Hello sir")
    assert ok is True
    assert "System.Speech" in " ".join(calls["cmd"])
    assert calls["input"] == "Hello sir"
    assert message


def test_synthesize_speech_empty_text() -> None:
    ok, _ = voice.synthesize_speech("   ")
    assert ok is True


def test_synthesize_speech_failure(monkeypatch) -> None:
    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="no voice installed")

    monkeypatch.setattr(voice.subprocess, "run", fake_run)
    ok, message = voice.synthesize_speech("hello")
    assert ok is False
    assert "no voice installed" in message


def test_recognize_speech_success(monkeypatch) -> None:
    calls: dict = {}

    def fake_run(cmd, **kwargs):
        calls["env"] = kwargs.get("env")
        return subprocess.CompletedProcess(cmd, 0, stdout="Jarvis open notepad", stderr="")

    monkeypatch.setattr(voice.subprocess, "run", fake_run)
    ok, text = voice.recognize_speech(5)
    assert ok is True
    assert text == "Jarvis open notepad"
    assert calls["env"]["JARVIS_STT_TIMEOUT"] == "5.0"


def test_recognize_speech_empty_and_error(monkeypatch) -> None:
    monkeypatch.setattr(
        voice.subprocess,
        "run",
        lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""),
    )
    ok, message = voice.recognize_speech()
    assert ok is False
    assert "did not catch" in message

    monkeypatch.setattr(
        voice.subprocess,
        "run",
        lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 2, stdout="", stderr="microphone missing"),
    )
    ok, message = voice.recognize_speech()
    assert ok is False
    assert "microphone missing" in message


def test_recognize_speech_timeout(monkeypatch) -> None:
    def fake_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr(voice.subprocess, "run", fake_run)
    ok, message = voice.recognize_speech()
    assert ok is False
    assert "timed out" in message
