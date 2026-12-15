"""Пути к данным приложения.

Часть контракта «Разработчик 2 → Разработчик 1»: функции по умолчанию
разрешают пути как для запуска из исходников, так и для собранного
PyInstaller-архива (``sys._MEIPASS``).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "MovieTop500"


def get_data_dir() -> Path:
    """Папка с данными приложения: ``data/`` рядом с проектом или в ``_MEIPASS``."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return base / "data"
    return Path(__file__).resolve().parent.parent / "data"


def get_movies_db_path() -> Path:
    """Путь к ``movies.db``."""
    return get_data_dir() / "movies.db"


def get_posters_dir() -> Path:
    """Папка с постерами ``data/posters/``."""
    return get_data_dir() / "posters"


def get_resources_dir() -> Path:
    """Папка ресурсов UI: ``app/resources`` рядом с проектом или в ``_MEIPASS``."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return base / "app" / "resources"
    return Path(__file__).resolve().parent / "resources"


def get_user_data_dir() -> Path:
    """Пользовательская папка ``%APPDATA%\\MovieTop500`` (создаётся при вызове)."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata)
    elif os.name == "nt":
        base = Path.home() / "AppData" / "Roaming"
    else:
        base = Path.home() / ".config"
    path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_user_db_path() -> Path:
    """Путь к пользовательской БД ``user.db``."""
    return get_user_data_dir() / "user.db"
