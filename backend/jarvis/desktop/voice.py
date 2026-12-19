"""Windows offline voice helpers using built-in System.Speech (SAPI5)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys


def _powershell() -> str:
    found = shutil.which("powershell")
    if found:
        return found
    system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    candidate = os.path.join(system_root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return candidate if os.path.isfile(candidate) else "powershell.exe"


def _flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def synthesize_speech(text: str, timeout: float = 60.0) -> tuple[bool, str]:
    """Speak text aloud with the built-in Windows voice (Microsoft David when available)."""
    clean = text.strip()
    if not clean:
        return True, "Nothing to speak."
    script = (
        "[Console]::InputEncoding=[Text.Encoding]::UTF8; "
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "try { $s.SelectVoice('Microsoft David Desktop') } catch { }; "
        "$s.Rate = 1; $s.Volume = 90; "
        "$text = [Console]::In.ReadToEnd(); "
        "if ($text.Trim().Length -gt 0) { $s.Speak($text) }; "
        "$s.Dispose()"
    )
    try:
        result = subprocess.run(
            [_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", script],
            input=clean,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=_flags(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Voice output failed: {type(exc).__name__}"
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        return False, detail[-1][:200] if detail else "Voice output failed."
    return True, "Spoken aloud."


def recognize_speech(timeout_seconds: float = 10.0) -> tuple[bool, str]:
    """Capture one spoken phrase from the default microphone via Windows Speech Recognition."""
    script = (
        "[Console]::InputEncoding=[Text.Encoding]::UTF8; "
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Speech; "
        "try { "
        "$r = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
        "$r.SetInputToDefaultAudioDevice(); "
        "$g = New-Object System.Speech.Recognition.DictationGrammar; "
        "$r.LoadGrammar($g); "
        "$seconds = [double]::Parse($env:JARVIS_STT_TIMEOUT); "
        "$result = $r.Recognize([TimeSpan]::FromSeconds($seconds)); "
        "if ($result -ne $null) { [Console]::Out.Write($result.Text) }; "
        "$r.Dispose(); "
        "} catch { [Console]::Error.Write($_.Exception.Message); exit 2 }"
    )
    env = os.environ.copy()
    env["JARVIS_STT_TIMEOUT"] = str(max(2.0, min(float(timeout_seconds), 30.0)))
    try:
        result = subprocess.run(
            [_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", script],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds + 15,
            env=env,
            creationflags=_flags(),
        )
    except subprocess.TimeoutExpired:
        return False, "Listening timed out."
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Microphone unavailable: {type(exc).__name__}"
    text = (result.stdout or "").strip()
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        message = detail[-1][:200] if detail else "Speech recognition is unavailable."
        return False, message
    if not text:
        return False, "I did not catch that. Try again."
    return True, text
