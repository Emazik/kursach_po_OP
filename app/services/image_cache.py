"""Кэширование постеров и изображений."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap

from app.paths import get_data_dir, get_posters_dir


class ImageCache:
    """Загружает постеры с диска и хранит уменьшенные копии в памяти."""

    def __init__(self) -> None:
        self._cache: dict[tuple[str, int, int], QPixmap] = {}

    def resolve_poster_path(self, poster_path: str | None) -> Path | None:
        """Найти файл постера по относительному пути из ``movies.db``."""
        if not poster_path:
            return None
        path = Path(poster_path)
        candidates: list[Path] = []
        if path.is_absolute():
            candidates.append(path)
        else:
            candidates.extend(
                [
                    get_data_dir() / path,
                    get_posters_dir() / path,
                    get_posters_dir() / path.name,
                ]
            )
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        return None

    def get_poster(self, poster_path: str | None, width: int, height: int) -> QPixmap:
        """Вернуть постер, вписанный в ``width`` x ``height``, или заглушку."""
        key = (poster_path or "", int(width), int(height))
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        result = QPixmap(int(width), int(height))
        result.fill(QColor("#252830"))

        source = QPixmap()
        resolved = self.resolve_poster_path(poster_path)
        if resolved is not None and source.load(str(resolved)):
            scaled = source.scaled(
                int(width),
                int(height),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter = QPainter(result)
            painter.drawPixmap(
                (result.width() - scaled.width()) // 2,
                (result.height() - scaled.height()) // 2,
                scaled,
            )
            painter.end()
        else:
            painter = QPainter(result)
            painter.setPen(QColor("#9aa0aa"))
            font = QFont()
            font.setPointSize(10)
            painter.setFont(font)
            painter.drawText(
                result.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Нет постера",
            )
            painter.end()

        self._cache[key] = result
        return result

    def clear(self) -> None:
        self._cache.clear()
