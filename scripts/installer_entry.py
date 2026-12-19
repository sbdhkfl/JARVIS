"""JARVIS 1.0 setup wizard and installer.

Installs the onedir JARVIS app into a permanent per-user folder, creates Start Menu/Desktop
shortcuts, registers an uninstall entry and optionally launches the app. The installed app runs
from its install folder and never extracts to a temporary directory on each launch.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path

APP_NAME = "JARVIS"
APP_VERSION = "1.0.0"
APP_DISPLAY = "JARVIS 1.0"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\JARVIS"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def default_install_dir() -> Path:
    base = (os.environ.get("LOCALAPPDATA") or "").strip()
    if not base:
        base = str(Path.home())
    return Path(base) / "Programs" / APP_NAME


def payload_path(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit)
    if getattr(sys, "frozen", False):
        meipass = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return meipass / "jarvis_payload.zip"
    return Path(__file__).resolve().parents[1] / "build" / "jarvis_payload.zip"


def _known_folder(csidl: int, fallback: Path) -> Path:
    if sys.platform != "win32":
        return fallback
    try:
        import ctypes

        buffer = ctypes.create_unicode_buffer(260)
        shell32 = getattr(getattr(ctypes, "windll", None), "shell32", None)
        if shell32 is not None and shell32.SHGetFolderPathW(0, csidl, 0, 0, buffer) == 0:
            return Path(buffer.value)
    except (OSError, AttributeError, ValueError):
        pass
    return fallback


def desktop_dir() -> Path:
    return _known_folder(0x10, Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop")


def start_menu_dir() -> Path:
    fallback = (
        Path(os.environ.get("APPDATA", str(Path.home())))
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
    )
    return _known_folder(0x02, fallback)


def _validate_install_dir(raw: str) -> Path:
    target = Path(raw).expanduser().resolve()
    if target.parent == target:
        raise ValueError("Choose an install folder, not a drive root.")
    if target.exists() and not target.is_dir():
        raise ValueError("The chosen install path is a file, not a folder.")
    return target


def extract_payload(
    archive: Path,
    target: Path,
    progress: Callable[[float, str], None] | None = None,
) -> None:
    """Extract the payload zip into `target`, rejecting path traversal entries."""
    target = target.resolve()
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        members = [info for info in bundle.infolist() if not info.is_dir()]
        total = max(1, sum(max(1, info.file_size) for info in members))
        done = 0
        for info in members:
            destination = (target / info.filename).resolve()
            if destination != target and target not in destination.parents:
                raise ValueError("The installer payload contains an unsafe path.")
            destination.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as source, open(destination, "wb") as sink:
                shutil.copyfileobj(source, sink)
            done += max(1, info.file_size)
            if progress is not None:
                progress(min(1.0, done / total), info.filename)


def _create_shortcut(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["JARVIS_LNK"] = str(link)
    env["JARVIS_TARGET"] = str(target)
    env["JARVIS_WORKDIR"] = str(target.parent)
    script = (
        "$ws = New-Object -ComObject WScript.Shell;"
        "$s = $ws.CreateShortcut($env:JARVIS_LNK);"
        "$s.TargetPath = $env:JARVIS_TARGET;"
        "$s.WorkingDirectory = $env:JARVIS_WORKDIR;"
        "$s.IconLocation = $env:JARVIS_TARGET + ',0';"
        "$s.Description = 'JARVIS local AI assistant';"
        "$s.Save()"
    )
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            script,
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        creationflags=CREATE_NO_WINDOW,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Could not create shortcut: {link}")


def _ps_quote(value: str) -> str:
    return value.replace("'", "''")


def _write_uninstaller(install_dir: Path) -> Path:
    script_path = install_dir / "uninstall.ps1"
    install_literal = _ps_quote(str(install_dir))
    content = f"""$ErrorActionPreference = 'SilentlyContinue'
$install = '{install_literal}'
Get-Process -Name 'JARVIS' | Stop-Process -Force
$desktop = [Environment]::GetFolderPath('Desktop')
$programs = [Environment]::GetFolderPath('Programs')
Remove-Item -LiteralPath (Join-Path $desktop 'JARVIS.lnk') -Force
Remove-Item -LiteralPath (Join-Path $programs 'JARVIS.lnk') -Force
Remove-Item -LiteralPath 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\JARVIS' -Recurse -Force
$cmd = 'ping 127.0.0.1 -n 2 >nul & rmdir /s /q "' + $install + '"'
Start-Process -WindowStyle Hidden -FilePath $env:ComSpec -ArgumentList '/c', $cmd
"""
    script_path.write_text(content, encoding="utf-8-sig")
    return script_path


def _write_registry(install_dir: Path, exe: Path, uninstall_script: Path) -> None:
    import winreg

    uninstall_command = (
        f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{uninstall_script}"'
    )
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_SET_VALUE
    ) as key:
        values = {
            "DisplayName": APP_DISPLAY,
            "DisplayVersion": APP_VERSION,
            "Publisher": "JARVIS",
            "InstallLocation": str(install_dir),
            "DisplayIcon": str(exe),
            "UninstallString": uninstall_command,
        }
        for name, value in values.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


def launch_installed(exe: Path) -> None:
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if sys.platform == "win32" else 0
    subprocess.Popen(
        [str(exe)],
        cwd=str(exe.parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )


def install_app(
    install_dir: Path | str,
    archive: Path | str,
    *,
    desktop_shortcut: bool = True,
    start_menu_shortcut: bool = True,
    write_registry: bool = True,
    launch: bool = False,
    progress: Callable[[float, str], None] | None = None,
) -> Path:
    target = _validate_install_dir(str(install_dir))
    archive_path = Path(archive)
    if not archive_path.is_file():
        raise FileNotFoundError("Installer payload is missing.")
    target.mkdir(parents=True, exist_ok=True)
    try:
        extract_payload(archive_path, target, progress)
    except PermissionError as exc:
        raise RuntimeError(
            "Could not write the install folder. Close JARVIS if it is running and try again."
        ) from exc
    exe = target / "JARVIS.exe"
    if not exe.is_file():
        raise RuntimeError("Installer payload is invalid (JARVIS.exe missing).")
    if write_registry:
        uninstall_script = _write_uninstaller(target)
        _write_registry(target, exe, uninstall_script)
    if desktop_shortcut:
        _create_shortcut(desktop_dir() / "JARVIS.lnk", exe)
    if start_menu_shortcut:
        _create_shortcut(start_menu_dir() / "JARVIS.lnk", exe)
    if launch:
        launch_installed(exe)
    return target


def run_gui(archive: Path) -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(f"{APP_DISPLAY} Setup")
    root.geometry("620x430")
    root.resizable(False, False)
    try:
        root.iconname(APP_NAME)
    except tk.TclError:
        pass

    install_dir = tk.StringVar(value=str(default_install_dir()))
    desktop_var = tk.BooleanVar(value=True)
    start_menu_var = tk.BooleanVar(value=True)
    launch_var = tk.BooleanVar(value=True)
    status_var = tk.StringVar(value="Ready to install for this user.")
    progress_var = tk.DoubleVar(value=0.0)
    state: dict[str, object] = {
        "running": False,
        "done": False,
        "reported": False,
        "progress": 0.0,
        "status": "Ready to install for this user.",
        "error": None,
        "target": None,
    }

    outer = ttk.Frame(root, padding=24)
    outer.pack(fill="both", expand=True)

    ttk.Label(outer, text=APP_DISPLAY, font=("Segoe UI", 22, "bold")).pack(anchor="w")
    ttk.Label(
        outer,
        text="Local AI assistant for NVIDIA API, Google Gemini API and local AI.",
        font=("Segoe UI", 10),
    ).pack(anchor="w", pady=(2, 16))

    folder_frame = ttk.Frame(outer)
    folder_frame.pack(fill="x")
    ttk.Label(folder_frame, text="Install folder:").pack(anchor="w")
    folder_row = ttk.Frame(folder_frame)
    folder_row.pack(fill="x", pady=(3, 10))
    folder_entry = ttk.Entry(folder_row, textvariable=install_dir)
    folder_entry.pack(side="left", fill="x", expand=True)

    def browse() -> None:
        chosen = filedialog.askdirectory(
            title="Choose JARVIS install folder",
            initialdir=install_dir.get() or str(default_install_dir()),
        )
        if chosen:
            install_dir.set(chosen)

    browse_button = ttk.Button(folder_row, text="Browse...", command=browse)
    browse_button.pack(side="left", padx=(8, 0))

    ttk.Checkbutton(outer, text="Create Desktop shortcut", variable=desktop_var).pack(
        anchor="w", pady=(2, 0)
    )
    ttk.Checkbutton(outer, text="Add Start Menu shortcut", variable=start_menu_var).pack(
        anchor="w", pady=(2, 0)
    )
    ttk.Checkbutton(outer, text="Launch JARVIS after installation", variable=launch_var).pack(
        anchor="w", pady=(2, 0)
    )

    ttk.Label(
        outer,
        text=(
            "No administrator rights required. Installs for the current user.\n"
            "API keys and chats stay on this computer."
        ),
        foreground="#555555",
    ).pack(anchor="w", pady=(12, 10))
    ttk.Progressbar(outer, variable=progress_var, maximum=100.0).pack(fill="x")
    ttk.Label(outer, textvariable=status_var).pack(anchor="w", pady=(6, 12))

    buttons = ttk.Frame(outer)
    buttons.pack(fill="x")
    install_button = ttk.Button(buttons, text="Install JARVIS")
    close_button = ttk.Button(buttons, text="Close", command=root.destroy)
    install_button.pack(side="right")
    close_button.pack(side="right", padx=(0, 8))

    def poll() -> None:
        progress_var.set(float(state["progress"]) * 100.0)
        status_var.set(str(state["status"]))
        if state["done"] and not state["reported"]:
            state["reported"] = True
            install_button.state(["!disabled"])
            browse_button.state(["!disabled"])
            folder_entry.state(["!disabled"])
            if state["error"]:
                messagebox.showerror(
                    "JARVIS Setup", f"Installation failed:\n\n{state['error']}", parent=root
                )
            else:
                target = str(state["target"])
                messagebox.showinfo(
                    "JARVIS Setup",
                    f"{APP_DISPLAY} installed to:\n{target}\n\n"
                    "Open JARVIS from the Start Menu or Desktop shortcut.",
                    parent=root,
                )
                root.destroy()
                return
        root.after(100, poll)

    def start_install() -> None:
        if state["running"]:
            return
        raw_dir = install_dir.get().strip()
        if not raw_dir:
            messagebox.showerror("JARVIS Setup", "Choose an install folder.", parent=root)
            return
        state.update(
            {
                "running": True,
                "done": False,
                "reported": False,
                "progress": 0.0,
                "status": "Installing...",
                "error": None,
                "target": None,
            }
        )
        install_button.state(["disabled"])
        browse_button.state(["disabled"])
        folder_entry.state(["disabled"])

        def report(value: float, name: str) -> None:
            state["progress"] = value
            state["status"] = f"Installing: {name}"[:90]

        def worker() -> None:
            try:
                target = install_app(
                    raw_dir,
                    archive,
                    desktop_shortcut=desktop_var.get(),
                    start_menu_shortcut=start_menu_var.get(),
                    write_registry=True,
                    launch=launch_var.get(),
                    progress=report,
                )
                state["progress"] = 1.0
                state["target"] = str(target)
                state["status"] = "Installation complete."
            except Exception as exc:  # noqa: BLE001 - shown to the user by the wizard
                state["error"] = str(exc)
                state["status"] = "Installation failed."
            finally:
                state["running"] = False
                state["done"] = True

        threading.Thread(target=worker, daemon=True).start()

    install_button.configure(command=start_install)
    root.protocol("WM_DELETE_WINDOW", lambda: None if state["running"] else root.destroy())
    root.after(100, poll)
    root.mainloop()
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="JARVIS-Setup-1.0")
    parser.add_argument("--silent", action="store_true", help="install without the wizard")
    parser.add_argument("--dir", default=None, help="install directory for silent install")
    parser.add_argument("--payload", default=None, help=argparse.SUPPRESS)
    parser.add_argument(
        "--no-desktop-shortcut", action="store_true", help="skip Desktop shortcut"
    )
    parser.add_argument(
        "--no-start-menu-shortcut", action="store_true", help="skip Start Menu shortcut"
    )
    parser.add_argument("--no-launch", action="store_true", help="do not launch after install")
    parser.add_argument("--no-registry", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    archive = payload_path(args.payload)
    if args.silent:
        try:
            install_app(
                args.dir or str(default_install_dir()),
                archive,
                desktop_shortcut=not args.no_desktop_shortcut,
                start_menu_shortcut=not args.no_start_menu_shortcut,
                write_registry=not args.no_registry,
                launch=not args.no_launch,
            )
        except Exception as exc:  # noqa: BLE001 - CLI failure
            if sys.stderr is not None:
                print(f"JARVIS Setup failed: {exc}", file=sys.stderr)
            return 1
        return 0
    if sys.platform != "win32":
        if sys.stderr is not None:
            print("JARVIS Setup requires Windows.", file=sys.stderr)
        return 1
    try:
        return run_gui(archive)
    except Exception as exc:  # noqa: BLE001 - surface wizard startup failures
        if sys.stderr is not None:
            print(f"JARVIS Setup failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
