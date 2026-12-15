# -*- mode: python ; coding: utf-8 -*-
"""Конфигурация PyInstaller для сборки movie-top500 в exe.

TODO: проверить datas (resources, trailer.html, styles.qss, иконку)
и при необходимости включить дополнительные hiddenimports.
"""

a = Analysis(
    ['app/main.py'],
    pathex=[],
    binaries=[],
    datas=[('app/resources', 'app/resources')],
    hiddenimports=[],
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
    name='movie-top500',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)
