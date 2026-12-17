"""Виджет показа трейлера."""
from __future__ import annotations

import os

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

_YOUTUBE_PROFILE_CONFIGURED = False
_YOUTUBE_INTERCEPTOR = None


class TrailerWidget(QWidget):
    """Показывает страницу трейлера YouTube во встроенном ``QWebEngineView``.

    Встраиваемый iframe YouTube в QtWebEngine возвращает ошибку 152-4
    (несовпадение origin/Referer), поэтому используется обычная страница
    просмотра YouTube. Для неё выставляется User-Agent Chrome и Referer.
    """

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
            self._view.setMinimumHeight(400)
            self._view.setObjectName("trailerView")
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

        self._view.load(
            QUrl(f"https://www.youtube.com/watch?v={self._video_id}&hl=ru")
        )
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
            from PySide6.QtWebEngineCore import (
                QWebEngineProfile,
                QWebEngineSettings,
                QWebEngineUrlRequestInterceptor,
            )
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except Exception:  # pragma: no cover - зависит от установленного пакета
            return None

        TrailerWidget._configure_youtube_profile(
            QWebEngineProfile, QWebEngineUrlRequestInterceptor
        )
        return QWebEngineView, QWebEngineSettings

    @staticmethod
    def _configure_youtube_profile(profile_cls, interceptor_cls) -> None:
        global _YOUTUBE_PROFILE_CONFIGURED, _YOUTUBE_INTERCEPTOR
        if _YOUTUBE_PROFILE_CONFIGURED:
            return
        profile = profile_cls.defaultProfile()
        profile.setHttpUserAgent(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/140.0.0.0 Safari/537.36"
        )

        class _YouTubeRefererInterceptor(interceptor_cls):
            def interceptRequest(self, info):  # noqa: N802 - Qt API
                host = info.requestUrl().host().lower()
                if (
                    host.endswith("youtube.com")
                    or host.endswith("youtube-nocookie.com")
                    or host.endswith("googlevideo.com")
                ):
                    info.setHttpHeader(b"Referer", b"https://www.youtube.com/")

        _YOUTUBE_INTERCEPTOR = _YouTubeRefererInterceptor(profile)
        profile.setUrlRequestInterceptor(_YOUTUBE_INTERCEPTOR)
        _YOUTUBE_PROFILE_CONFIGURED = True

    def _open_external(self) -> None:
        if self._video_id:
            QDesktopServices.openUrl(
                QUrl(f"https://www.youtube.com/watch?v={self._video_id}")
            )
