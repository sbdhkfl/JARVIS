# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).resolve()
backend = root / "backend"

hiddenimports = [
    *collect_submodules("jarvis"),
    *collect_submodules("uvicorn"),
    "websockets",
    "httptools",
    "h11",
]

a = Analysis(
    [str(root / "scripts" / "jarvis_entry.py")],
    pathex=[str(backend)],
    binaries=[],
    datas=[(str(root / "backend" / "jarvis" / "web"), "jarvis/web")],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JARVIS",
    icon=str(root / "packaging" / "jarvis.ico"),
    version=str(root / "packaging" / "version_info.txt"),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="JARVIS",
)
