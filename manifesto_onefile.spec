# -*- mode: python ; coding: utf-8 -*-

from __future__ import annotations

import os
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None

def _spec_root() -> str:
    """
    PyInstaller executa o spec via exec() e nem sempre define __file__.
    Em geral, injeta SPECPATH (diretório do spec). Usamos ele quando disponível.
    Fallback: diretório atual (onde o comando foi rodado).
    """
    sp = globals().get("SPECPATH", None)
    if sp and isinstance(sp, str) and sp.strip():
        return os.path.abspath(sp)
    return os.path.abspath(os.getcwd())

PROJECT_ROOT = _spec_root()
APP_DIR = os.path.join(PROJECT_ROOT, "app")
ENTRY_SCRIPT = os.path.join(APP_DIR, "main.py")

# ---- Data files (somente o necessário do app) ----
datas = [
    (os.path.join(APP_DIR, "adapters", "ui_qt", "qss", "neon.qss"),
     os.path.join("app", "adapters", "ui_qt", "qss")),
]

# ---- Hidden imports ----
hiddenimports = []
hiddenimports += collect_submodules("qtpy")
hiddenimports += [
    "PySide6",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
]

# ---- Excludes (corta módulos pesados do Qt) ----
excludes = [
    # Web / QML / Quick
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebChannel",

    # Multimedia / 3D / extras
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DExtras",

    # Bluetooth / NFC / Sensors / etc
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtSensors",
    "PySide6.QtPositioning",

    # Charts, SerialPort, etc
    "PySide6.QtCharts",
    "PySide6.QtSerialPort",

    # NetworkAuth (geralmente não necessário)
    "PySide6.QtNetworkAuth",
]

a = Analysis(
    [ENTRY_SCRIPT],
    pathex=[PROJECT_ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    cipher=block_cipher,
    noarchive=True,  # tende a reduzir custo de extração do PYZ
    optimize=2,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="manifesto",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,  # compare com False em benchmark real
    upx_exclude=[
        "qwindows.dll",
        "Qt6Core.dll",
        "Qt6Gui.dll",
        "Qt6Widgets.dll",
    ],
    console=False,
    disable_windowed_traceback=True,
)
