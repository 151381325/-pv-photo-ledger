# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

# PyInstaller sets SPECPATH to the directory containing this .spec file
# (e.g. D:\...\pv-photo-ledger\packaging), not the file path itself.
# Therefore .parent gives the project root — do NOT change to .parent.parent.
_PROJECT_ROOT = Path(SPECPATH).resolve().parent

a = Analysis(
    [str(_PROJECT_ROOT / "app" / "main.py")],
    pathex=[str(_PROJECT_ROOT)],
    binaries=[],
    datas=collect_data_files("PySide6"),
    hiddenimports=[
        "openpyxl",
        "PIL",
        "PIL.Image",
        "PIL.ImageOps",
    ],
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
    name="光伏施工照片台账",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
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
    upx=True,
    upx_exclude=[],
    name="光伏施工照片台账",
)
