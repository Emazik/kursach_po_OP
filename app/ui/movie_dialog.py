"""Диалог с подробной информацией о фильме."""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.models.repository import MovieRepository
from app.models.user_repository import UserRepository
from app.services.image_cache import ImageCache
from app.ui.trailer_widget import TrailerWidget


def _format_rating(value: float | None) -> str:
    return f"{value:.1f}" if value is not None else "—"


def _format_votes(value: int | None) -> str:
    if value is None:
        return "нет данных"
    return f"{value:,}".replace(",", " ") + " оценок"


class MovieDialog(QDialog):
    """Подробная карточка фильма: описание, рейтинги, трейлер и актёры."""

    def __init__(
        self,
        movie_id: int,
        movie_repository: MovieRepository,
        user_repository: UserRepository,
        image_cache: ImageCache,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.movie_id = movie_id
        self.movie_repository = movie_repository
        self.user_repository = user_repository
        self.image_cache = image_cache
        self.movie = self.movie_repository.get_movie(movie_id)
        self.setObjectName("movieDialog")

        if self.movie is None:
            self.setWindowTitle("Фильм не найден")
            layout = QVBoxLayout(self)
            label = QLabel("Информация о фильме не найдена.", self)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(label)
            close_button = QPushButton("Закрыть", self)
            close_button.clicked.connect(self.accept)
            layout.addWidget(close_button, 0, Qt.AlignmentFlag.AlignRight)
            self.resize(520, 220)
            return

        self.setWindowTitle(self.movie.title_ru)
        self.resize(1020, 900)
        self.setMinimumSize(860, 700)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(8)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setObjectName("dialogScroll")
        content = QWidget(scroll)
        content.setObjectName("dialogContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(12)

        # --- Верхняя часть: постер + сведения ---
        top = QHBoxLayout()
        top.setSpacing(18)

        poster = QLabel(content)
        poster.setObjectName("dialogPoster")
        poster.setFixedSize(230, 345)
        poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        poster.setPixmap(self.image_cache.get_poster(self.movie.poster_path, 230, 345))
        top.addWidget(poster, 0, Qt.AlignmentFlag.AlignTop)

        info = QVBoxLayout()
        info.setSpacing(8)

        title = QLabel(self.movie.title_ru, content)
        title.setObjectName("dialogTitle")
        title.setWordWrap(True)
        info.addWidget(title)

        if self.movie.title_original:
            original = QLabel(self.movie.title_original, content)
            original.setObjectName("movieOriginal")
            original.setWordWrap(True)
            info.addWidget(original)

        meta_parts: list[str] = []
        if self.movie.year is not None:
            meta_parts.append(str(self.movie.year))
        if self.movie.runtime_minutes is not None:
            meta_parts.append(f"{self.movie.runtime_minutes} мин")
        if self.movie.genres:
            meta_parts.append(", ".join(self.movie.genres))
        meta = QLabel("  ·  ".join(meta_parts) if meta_parts else "Данные не указаны", content)
        meta.setObjectName("movieMeta")
        meta.setWordWrap(True)
        info.addWidget(meta)

        ratings = QHBoxLayout()
        ratings.setSpacing(8)
        ratings.addWidget(
            self._rating_badge(
                "Кинопоиск",
                self.movie.kp_rating,
                self.movie.kp_votes,
                content,
            )
        )
        ratings.addWidget(
            self._rating_badge(
                "IMDb",
                self.movie.imdb_rating,
                self.movie.imdb_votes,
                content,
            )
        )
        ratings.addWidget(
            self._rating_badge(
                "Рейтинг сайта",
                self.movie.own_rating,
                None,
                content,
            )
        )
        ratings.addStretch(1)
        info.addLayout(ratings)

        description = QTextBrowser(content)
        description.setObjectName("description")
        description.setPlainText(
            self.movie.description or "Описание фильма отсутствует."
        )
        description.setFixedHeight(112)
        description.setOpenExternalLinks(False)
        info.addWidget(description)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.favorite_button = QPushButton(content)
        self.favorite_button.setObjectName("dialogFavoriteButton")
        self.favorite_button.setCheckable(True)
        self.favorite_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.favorite_button.clicked.connect(self._on_favorite_clicked)
        controls.addWidget(self.favorite_button)

        controls.addSpacing(12)
        controls.addWidget(QLabel("Ваша оценка:", content))
        self.rating_combo = QComboBox(content)
        self.rating_combo.setObjectName("ratingCombo")
        self.rating_combo.addItem("Не оценён", 0)
        for score in range(1, 11):
            self.rating_combo.addItem(str(score), score)
        self.rating_combo.currentIndexChanged.connect(self._on_rating_changed)
        controls.addWidget(self.rating_combo)
        controls.addStretch(1)
        info.addLayout(controls)
        info.addStretch(1)

        top.addLayout(info, 1)
        layout.addLayout(top)

        # --- Трейлер ---
        trailer_title = QLabel("Трейлер", content)
        trailer_title.setObjectName("sectionTitle")
        layout.addWidget(trailer_title)
        self.trailer_widget = TrailerWidget(content)
        self.trailer_widget.set_trailer(self.movie.trailer_youtube_id)
        layout.addWidget(self.trailer_widget)

        # --- Актёры ---
        cast_title = QLabel("В главных ролях", content)
        cast_title.setObjectName("sectionTitle")
        layout.addWidget(cast_title)

        self.cast_list = QListWidget(content)
        self.cast_list.setObjectName("castList")
        self.cast_list.setFixedHeight(150)
        for member in self.movie.cast:
            name = member.person.name_ru
            text = (
                f"{name} — {member.character_name}"
                if member.character_name
                else name
            )
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, member.person.id)
            item.setToolTip("Двойной клик — фильмография актёра")
            self.cast_list.addItem(item)
        if not self.movie.cast:
            empty = QListWidgetItem("Информация об актёрах отсутствует")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.cast_list.addItem(empty)
        self.cast_list.itemDoubleClicked.connect(self._open_actor)
        layout.addWidget(self.cast_list)

        hint = QLabel(
            "Двойной клик по актёру открывает список его фильмов.", content
        )
        hint.setObjectName("hintLabel")
        layout.addWidget(hint)
        layout.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        close_button = QPushButton("Закрыть", self)
        close_button.setObjectName("secondaryButton")
        close_button.clicked.connect(self.accept)
        bottom.addWidget(close_button)
        outer.addLayout(bottom)

        self._refresh_user_state()

    def _rating_badge(
        self,
        caption: str,
        rating: float | None,
        votes: int | None,
        parent: QWidget,
    ) -> QLabel:
        lines = [caption, _format_rating(rating)]
        if votes is not None:
            lines.append(_format_votes(votes))
        label = QLabel("\n".join(lines), parent)
        label.setObjectName("ratingBadge")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setMinimumWidth(120)
        return label

    def _refresh_user_state(self) -> None:
        if self.movie is None:
            return
        favorite = self.user_repository.is_favorite(self.movie.id)
        self.favorite_button.setChecked(favorite)
        self.favorite_button.setText(
            "★ В избранном" if favorite else "☆ В избранное"
        )
        self.favorite_button.setToolTip(
            "Убрать из избранного" if favorite else "Добавить в избранное"
        )
        current_score = self.user_repository.get_rating(self.movie.id) or 0
        index = self.rating_combo.findData(current_score)
        with QSignalBlocker(self.rating_combo):
            self.rating_combo.setCurrentIndex(index if index >= 0 else 0)

    def _on_favorite_clicked(self, checked: bool) -> None:
        if self.movie is None:
            return
        try:
            if checked:
                self.user_repository.add_favorite(self.movie.id)
            else:
                self.user_repository.remove_favorite(self.movie.id)
        except Exception as exc:  # pragma: no cover - защита от ошибок БД
            QMessageBox.warning(
                self, "Ошибка", f"Не удалось изменить избранное:\n{exc}"
            )
            self._refresh_user_state()
            return
        self._refresh_user_state()

    def _on_rating_changed(self, _index: int) -> None:
        if self.movie is None:
            return
        score = int(self.rating_combo.currentData() or 0)
        try:
            if score == 0:
                self.user_repository.clear_rating(self.movie.id)
            else:
                self.user_repository.set_rating(self.movie.id, score)
        except Exception as exc:  # pragma: no cover - защита от ошибок БД
            QMessageBox.warning(
                self, "Ошибка", f"Не удалось сохранить оценку:\n{exc}"
            )
            self._refresh_user_state()

    def _open_actor(self, item: QListWidgetItem) -> None:
        person_id = item.data(Qt.ItemDataRole.UserRole)
        if person_id is None:
            return
        from app.ui.actor_dialog import ActorDialog

        dialog = ActorDialog(
            self.movie_repository,
            self.user_repository,
            self.image_cache,
            int(person_id),
            parent=self,
        )
        dialog.exec()
        self._refresh_user_state()
