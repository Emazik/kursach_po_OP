"""Точка входа приложения movie-top500.

Запуск из корня проекта: ``python -m app.main`` или через ``run.bat``.
"""
from __future__ import annotations

import os
import sys

if os.environ.get("DSH_SHELL") == "1":
    # Chromium в песочнице DSH не запускается в обычном режиме.
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    os.environ.setdefault(
        "QTWEBENGINE_CHROMIUM_FLAGS",
        "--no-sandbox --disable-gpu --single-process",
    )

from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from app.paths import get_movies_db_path, get_resources_dir
from app.ui.main_window import MainWindow


def load_stylesheet() -> str:
    """Прочитать QSS-тему из ресурсов приложения."""
    try:
        return (get_resources_dir() / "styles.qss").read_text(encoding="utf-8")
    except OSError:
        return ""


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("MovieTop500")
    app.setOrganizationName("MovieTop500")
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(load_stylesheet())
    icon_path = get_resources_dir() / "icon.ico"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    db_path = get_movies_db_path()
    if not db_path.is_file():
        QMessageBox.critical(
            None,
            "Топ-500 фильмов",
            "База фильмов не найдена:\n"
            f"{db_path}\n\n"
            "Сначала соберите данные скриптами из папки scripts.",
        )
        return 1

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
