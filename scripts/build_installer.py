"""Build the permanent onedir app, portable ZIP and native no-temp Windows installer."""

from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
BUILD = ROOT / "build"
PYTHON = sys.executable
ICON = ROOT / "packaging" / "jarvis.ico"


def app_version() -> str:
    namespace: dict[str, str] = {}
    source = (ROOT / "backend" / "jarvis" / "__init__.py").read_text(encoding="utf-8")
    exec(compile(source, "jarvis/__init__.py", "exec"), namespace)  # noqa: S102 - trusted repo file
    return str(namespace.get("__version__", "0.0.0"))


def run_pyinstaller(spec: Path) -> None:
    result = subprocess.run(
        [PYTHON, "-m", "PyInstaller", "--noconfirm", "--clean", str(spec)],
        cwd=str(ROOT),
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def make_zip(source_dir: Path, archive: Path) -> None:
    archive.parent.mkdir(parents=True, exist_ok=True)
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in sorted(source_dir.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(source_dir).as_posix()
            bundle.write(path, arcname=relative)


def find_csc() -> Path:
    windows = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or "C:/Windows")
    candidates = [
        windows / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe",
        windows / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise SystemExit("Could not find the .NET Framework C# compiler (csc.exe).")


def compile_native_installer(portable: Path, installer: Path) -> None:
    source = ROOT / "scripts" / "JARVISSetup.cs"
    csc = find_csc()
    if installer.exists():
        installer.unlink()
    command = [
        str(csc),
        "/nologo",
        "/target:winexe",
        "/optimize+",
        "/platform:anycpu",
        f"/out:{installer}",
        f"/win32icon:{ICON}",
        "/reference:System.dll",
        "/reference:System.Core.dll",
        "/reference:System.Windows.Forms.dll",
        "/reference:System.Drawing.dll",
        "/reference:System.IO.Compression.dll",
        "/reference:System.IO.Compression.FileSystem.dll",
        f"/resource:{portable},jarvis_payload.zip",
        str(source),
    ]
    temp_dir = BUILD / "csc-temp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TEMP"] = str(temp_dir)
    env["TMP"] = str(temp_dir)
    result = subprocess.run(command, cwd=str(ROOT), env=env, check=False)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def main() -> int:
    version = app_version()
    print(f"[1/3] Building onedir JARVIS {version} app (no per-launch temp extraction)...", flush=True)
    run_pyinstaller(ROOT / "jarvis_app.spec")
    app_dir = DIST / "JARVIS"
    exe = app_dir / "JARVIS.exe"
    if not exe.is_file():
        raise SystemExit(f"Expected app executable missing: {exe}")

    print("[2/3] Creating portable ZIP...", flush=True)
    portable = DIST / f"JARVIS-Portable-{version}.zip"
    make_zip(app_dir, portable)

    print("[3/3] Compiling native no-temp Windows installer...", flush=True)
    installer = DIST / f"JARVIS-Setup-{version}.exe"
    compile_native_installer(portable, installer)
    if not installer.is_file():
        raise SystemExit(f"Expected installer missing: {installer}")

    print("[4/4] Done:", flush=True)
    print(f"  Installer: {installer} ({installer.stat().st_size:,} bytes)")
    print(f"  Portable:  {portable} ({portable.stat().st_size:,} bytes)")
    print(f"  App dir:   {app_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
