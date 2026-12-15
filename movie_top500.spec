# -*- mode: python ; coding: utf-8 -*-
"""Конфигурация PyInstaller для сборки movie-top500 в exe.

Сборка одним файлом: ``pyinstaller --clean --noconfirm movie_top500.spec``.
Внутрь упаковываются данные (movies.db и постеры, если они уже собраны),
ресурсы UI и QtWebEngine для встроенного трейлера.
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

project_root = Path(SPECPATH)

datas = [(str(project_root / "app" / "resources"), "app/resources")]

movies_db = project_root / "data" / "movies.db"
if movies_db.exists():
    datas.append((str(movies_db), "data"))
posters_dir = project_root / "data" / "posters"
if posters_dir.exists():
    datas.append((str(posters_dir), "data/posters"))

hiddenimports = [
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebChannel",
    "PySide6.QtNetwork",
    "PySide6.QtPrintSupport",
]
binaries = []
for package in ("PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

icon_path = project_root / "app" / "resources" / "icon.ico"
icon = str(icon_path) if icon_path.exists() else None

a = Analysis(
    ['app/main.py'],
    pathex=[str(project_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='MovieTop500',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=icon,
)
