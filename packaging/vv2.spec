# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for vv2.

Build on Windows from the project root:

    pyinstaller --noconfirm --clean packaging\\vv2.spec

Output:
    dist\\vv2\\vv2.exe
"""

from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 - provided by PyInstaller
SRC = ROOT / "src"

datas = []
binaries = []
hiddenimports = []

# omnivoice is imported lazily inside functions, so PyInstaller cannot see it.
hiddenimports += [m for m in collect_submodules("omnivoice") if ".cli" not in m]
datas += collect_data_files("omnivoice")

# faster-whisper is also imported lazily (inside the ASR worker thread).
hiddenimports += ["faster_whisper", "ctranslate2"]
datas += collect_data_files("faster_whisper")
binaries += collect_dynamic_libs("ctranslate2")

# Native audio libraries and their bundled DLLs.
for package in ("sounddevice", "soundfile", "soxr"):
    datas += collect_data_files(package)
    binaries += collect_dynamic_libs(package)

# PyAV carries the FFmpeg DLLs used by faster-whisper.
datas += collect_data_files("av")
binaries += collect_dynamic_libs("av")

# transformers loads `kernels` dynamically and it reads python_depends.json
# at import time; without it the app fails with "Cannot load dependency data".
datas += collect_data_files("kernels")
hiddenimports += ["kernels", "kernels._internals.python_deps"]

hiddenimports += [
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
]

# Optional RVC voice-conversion backend, only bundled when installed.
import importlib.util

if importlib.util.find_spec("rvc_python") is not None:
    hiddenimports += collect_submodules("rvc_python")
    datas += collect_data_files("rvc_python")
    binaries += collect_dynamic_libs("rvc_python")

excludes = [
    "tkinter",      # only used by the standalone setup UI
    "tensorboardX",  # OmniVoice training extras
    "webdataset",
    "pytest",
]

icon = ROOT / "packaging" / "icon.ico"

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="vv2",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(icon) if icon.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="vv2",
)
