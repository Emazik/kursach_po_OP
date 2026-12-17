"""Виджет показа трейлера."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from app.paths import get_resources_dir

# Базовый URL страницы не должен быть youtube.com: иначе YouTube
# отклоняет iframe-встраивание (ошибка 152-4), поэтому используем
# нейтральный origin приложения.
TRAILER_BASE_URL = "https://movie-top500.local/"


class TrailerWidget(QWidget):
    """Встраивает YouTube-плеер через локальный HTML-шаблон ``trailer.html``."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._video_id: str | None = None
        self._view = None

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)

        self._placeholder = QLabel("Трейлер не найден", self)
        self._placeholder.setObjectName("trailerPlaceholder")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder.setMinimumHeight(120)

        self._open_button = QPushButton("Открыть трейлер в браузере", self)
        self._open_button.setObjectName("secondaryButton")
        self._open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_button.clicked.connect(self._open_external)
        self._open_button.hide()

        self._layout.addWidget(self._placeholder, 1)
        self._layout.addWidget(self._open_button, 0, Qt.AlignmentFlag.AlignRight)

    @property
    def video_id(self) -> str | None:
        return self._video_id

    def set_trailer(self, youtube_id: str | None) -> None:
        """Показать трейлер по YouTube ID или заглушку, если ID нет."""
        self._video_id = (youtube_id or "").strip() or None
        if self._video_id is None:
            if self._view is not None:
                self._view.hide()
            self._placeholder.setText("Трейлер не найден")
            self._placeholder.show()
            self._open_button.hide()
            return

        webengine = self._import_webengine()
        if webengine is None:
            if self._view is not None:
                self._view.hide()
            self._placeholder.setText(
                "Встроенный видеоплеер недоступен.\n"
                "Откройте трейлер в браузере."
            )
            self._placeholder.show()
            self._open_button.show()
            return

        QWebEngineView, QWebEngineSettings = webengine
        if self._view is None:
            self._view = QWebEngineView(self)
            self._view.setMinimumHeight(360)
            settings = self._view.settings()
            settings.setAttribute(
                QWebEngineSettings.WebAttribute.JavascriptEnabled, True
            )
            settings.setAttribute(
                QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False
            )
            try:
                settings.setAttribute(
                    QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture,
                    False,
                )
            except Exception:
                pass
            self._layout.insertWidget(0, self._view, 1)

        template = self._load_template()
        html = template.replace("{{VIDEO_ID}}", self._video_id)
        self._view.setHtml(html, QUrl(TRAILER_BASE_URL))
        self._view.show()
        self._placeholder.hide()
        self._open_button.show()

    @staticmethod
    def _import_webengine():
        """Лениво импортировать QtWebEngine: он нужен только при показе видео."""
        if os.environ.get("MOVIETOP500_DISABLE_WEBENGINE", "").strip().lower() in {
            "1",
            "true",
            "yes",
        }:
            return None
        # В песочнице DSH Chromium не может стартовать в обычном режиме;
        # single-process позволяет встроенному плееру работать и там.
        if os.environ.get("DSH_SHELL") == "1":
            os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
            os.environ.setdefault(
                "QTWEBENGINE_CHROMIUM_FLAGS",
                "--no-sandbox --disable-gpu --single-process",
            )
        try:
            from PySide6.QtWebEngineCore import QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView

            return QWebEngineView, QWebEngineSettings
        except Exception:  # pragma: no cover - зависит от установленного пакета
            return None

    def _open_external(self) -> None:
        if self._video_id:
            QDesktopServices.openUrl(
                QUrl(f"https://www.youtube.com/watch?v={self._video_id}")
            )

    @staticmethod
    def _load_template() -> str:
        path: Path = get_resources_dir() / "trailer.html"
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            return (
                "<!DOCTYPE html><html><body style='margin:0;background:#000'>"
                "<iframe width='100%' height='100%' frameborder='0' "
                "src='https://www.youtube.com/embed/{{VIDEO_ID}}?rel=0&autoplay=0' "
                "allowfullscreen></iframe></body></html>"
            )
