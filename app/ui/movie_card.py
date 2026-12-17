"""Карточка фильма для списка/сетки."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QVBoxLayout,
)

from app.models.dataclasses import MovieCard
from app.services.image_cache import ImageCache


def _format_rating(value: float | None) -> str:
    return f"{value:.1f}" if value is not None else "—"


class MovieCardWidget(QFrame):
    """Карточка фильма в каталоге: постер, название, год и рейтинг."""

    CARD_WIDTH = 198

    clicked = Signal(int)
    favoriteToggled = Signal(int, bool)

    def __init__(
        self,
        movie: MovieCard,
        user_rating: int | None,
        is_favorite: bool,
        image_cache: ImageCache,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.movie = movie
        self.setObjectName("movieCard")
        self.setFixedWidth(self.CARD_WIDTH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(
            f"Кинопоиск: {_format_rating(movie.kp_rating)}  ·  "
            f"IMDb: {_format_rating(movie.imdb_rating)}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 10)
        layout.setSpacing(5)

        poster = QLabel(self)
        poster.setObjectName("posterLabel")
        poster.setFixedSize(182, 268)
        poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        poster.setPixmap(image_cache.get_poster(movie.poster_path, 182, 268))
        poster.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(poster)

        title = QLabel(movie.title_ru, self)
        title.setObjectName("movieTitle")
        title.setWordWrap(True)
        title.setFixedHeight(42)
        title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(title)

        meta = QLabel(str(movie.year) if movie.year else "Год не указан", self)
        meta.setObjectName("movieMeta")
        meta.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(meta)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(4)

        own = QLabel(f"★ {_format_rating(movie.own_rating)}", self)
        own.setObjectName("ownRating")
        own.setToolTip("Собственный рейтинг сайта")
        own.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        bottom.addWidget(own)

        if user_rating is not None:
            my_rating = QLabel(f"Моя: {user_rating}", self)
            my_rating.setObjectName("userRating")
            my_rating.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            bottom.addWidget(my_rating)

        bottom.addStretch(1)

        self.favorite_button = QToolButton(self)
        self.favorite_button.setObjectName("cardFavoriteButton")
        self.favorite_button.setCheckable(True)
        self.favorite_button.setChecked(bool(is_favorite))
        self.favorite_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.favorite_button.setToolTip(
            "Убрать из избранного" if is_favorite else "Добавить в избранное"
        )
        self.favorite_button.setText("★" if is_favorite else "☆")
        self.favorite_button.setAutoRaise(True)
        self.favorite_button.clicked.connect(self._on_favorite_clicked)
        bottom.addWidget(self.favorite_button)

        layout.addLayout(bottom)

    def _on_favorite_clicked(self, checked: bool) -> None:
        self.favorite_button.setText("★" if checked else "☆")
        self.favorite_button.setToolTip(
            "Убрать из избранного" if checked else "Добавить в избранное"
        )
        self.favoriteToggled.emit(self.movie.id, checked)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.movie.id)
        super().mouseReleaseEvent(event)
