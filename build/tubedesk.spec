# -*- mode: python ; coding: utf-8 -*-
"""Lean TubeDesk onedir spec. CUDA DLLs only when TUBEDESK_BUNDLE_CUDA=1."""

from __future__ import annotations

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

SPECDIR = Path(SPECPATH).resolve()
ROOT = SPECDIR.parent

block_cipher = None

datas = [
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "portal" / "templates"), "portal/templates"),
    (str(ROOT / "portal" / "static"), "portal/static"),
    (str(ROOT / "client_secrets.example.json"), "."),
    (str(ROOT / ".env.example"), "."),
]
for _opt_rel in ("data/channel_memory.example.json", "data/description_footer.example.txt"):
    _opt_path = ROOT / _opt_rel
    if _opt_path.is_file():
        datas.append((str(_opt_path), "data"))
datas += collect_data_files("faster_whisper")
datas += collect_data_files("imageio_ffmpeg")
datas += collect_data_files("ctranslate2")
# Option A: bundle lightweight Playwright driver only (NO Chromium binaries);
# runtime launches the user's installed Chrome or Microsoft Edge.
datas += collect_data_files("playwright")

binaries = []
binaries += collect_dynamic_libs("ctranslate2")
binaries += collect_dynamic_libs("imageio_ffmpeg")

if (
    os.environ.get("TUBEDESK_BUNDLE_CUDA", "") or os.environ.get("VIDSTUDIO_BUNDLE_CUDA", "")
).strip().lower() in ("1", "true", "yes"):
    nvidia_root = ROOT / "venv" / "Lib" / "site-packages" / "nvidia"
    for sub in ("cublas", "cudnn", "cuda_runtime", "cuda_nvrtc"):
        bin_dir = nvidia_root / sub / "bin"
        if not bin_dir.is_dir():
            continue
        for dll in bin_dir.glob("*.dll"):
            binaries.append((str(dll), "."))

def _discover_package_modules(pkg_name: str, skip: set[str] | None = None) -> list[str]:
    """Recursively include every .py module so lazy/PEP 562 imports are never dropped."""
    skip_set = skip or set()
    pkg_dir = ROOT / pkg_name
    found: list[str] = []
    if not pkg_dir.is_dir():
        return found
    for py_file in sorted(pkg_dir.rglob("*.py")):
        rel = py_file.relative_to(ROOT).with_suffix("")
        parts = rel.parts
        if parts[-1] == "__init__":
            mod = ".".join(parts[:-1])
        else:
            mod = ".".join(parts)
        if not mod or mod in skip_set or "__pycache__" in parts:
            continue
        found.append(mod)
    return found


hiddenimports = [
    "uvicorn",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "ctranslate2",
    "faster_whisper",
    "imageio_ffmpeg",
    "googleapiclient",
    "google.oauth2.credentials",
    "google_auth_oauthlib.flow",
    "PyQt6.QtCore",
    "PyQt6.QtGui",
    "PyQt6.QtSvg",
    "PyQt6.QtWidgets",
    "playwright",
    "playwright.sync_api",
]
hiddenimports += _discover_package_modules("core")
hiddenimports += _discover_package_modules("ui", skip={"ui.app"})
hiddenimports += _discover_package_modules("portal")
hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("faster_whisper")
hiddenimports = sorted(set(hiddenimports))

excludes = [
    "torch",
    "torchvision",
    "torchaudio",
    "streamlit",
    "pytest",
    "tkinter",
    "matplotlib",
    "scipy",
    "notebook",
    "IPython",
    "IPython.core",
    # Streamlit/pandas leftovers unused by PyQt6 desktop + FastAPI portal
    "pandas",
    "pyarrow",
    "altair",
    "pydeck",
    "tornado",
    "pyarrow.lib",
    "pyarrow.parquet",
    # Desktop uses QtCore / QtGui / QtWidgets only
    "PyQt6.QtQml",
    "PyQt6.QtQuick",
    "PyQt6.QtQuickWidgets",
    "PyQt6.QtWebEngine",
    "PyQt6.QtWebEngineCore",
    "PyQt6.QtWebEngineWidgets",
    "PyQt6.QtWebEngineQuick",
    "PyQt6.Qt3DCore",
    "PyQt6.Qt3DRender",
    "PyQt6.Qt3DInput",
    "PyQt6.Qt3DLogic",
    "PyQt6.Qt3DAnimation",
    "PyQt6.Qt3DExtras",
    "PyQt6.QtMultimedia",
    "PyQt6.QtMultimediaWidgets",
    "PyQt6.QtBluetooth",
    "PyQt6.QtNfc",
    "PyQt6.QtPositioning",
    "PyQt6.QtSensors",
    "PyQt6.QtSerialPort",
    "PyQt6.QtSql",
    "PyQt6.QtTest",
    "PyQt6.QtXml",
    "PyQt6.QtPdf",
    "PyQt6.QtPdfWidgets",
    "PyQt6.QtWebChannel",
    "PyQt6.QtWebSockets",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

def _keep_frozen_entry(entry) -> bool:
    src = str(entry[0]).replace("\\", "/").lower()
    dest = str(entry[1]).replace("\\", "/").lower()
    blob = f"{src} {dest}"
    # Keep lightweight playwright driver (including driver/node.exe),
    # but never bundle Chromium/Firefox/WebKit browser binaries or raw source brand PNGs.
    if "pyarrow" in blob or "ms-playwright" in blob or "chromium-" in blob or "assets/brand/" in blob:
        return False
    banned_qt = ("qtwebengine", "qtqml", "qtquick", "qt3d")
    return not any(token in blob for token in banned_qt)

a.binaries = [item for item in a.binaries if _keep_frozen_entry(item)]
a.datas = [item for item in a.datas if _keep_frozen_entry(item)]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TubeDesk",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "tubedesk.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="TubeDesk",
)
