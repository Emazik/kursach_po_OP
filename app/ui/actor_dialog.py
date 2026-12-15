"""Диалог с информацией об актёре."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from app.models.repository import MovieRepository
from app.models.user_repository import UserRepository
from app.services.image_cache import ImageCache


class ActorDialog(QDialog):
    """Показывает актёра и фильмы из каталога, где он снимался."""

    def __init__(
        self,
        movie_repository: MovieRepository,
        user_repository: UserRepository,
        image_cache: ImageCache,
        person_id: int,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.movie_repository = movie_repository
        self.user_repository = user_repository
        self.image_cache = image_cache
        self.person_id = person_id
        self.setObjectName("actorDialog")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        person = self.movie_repository.get_actor(person_id)
        if person is None:
            self.setWindowTitle("Актёр не найден")
            missing = QLabel("Информация об актёре не найдена.", self)
            missing.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(missing)
            close_button = QPushButton("Закрыть", self)
            close_button.clicked.connect(self.accept)
            layout.addWidget(close_button, 0, Qt.AlignmentFlag.AlignRight)
            self.resize(520, 260)
            return

        self.person = person
        self.setWindowTitle(f"Актёр — {person.name_ru}")
        self.resize(720, 580)

        title = QLabel(person.name_ru, self)
        title.setObjectName("dialogTitle")
        layout.addWidget(title)
        if person.name_en:
            subtitle = QLabel(person.name_en, self)
            subtitle.setObjectName("movieOriginal")
            layout.addWidget(subtitle)

        caption = QLabel(
            "Фильмы из каталога, в которых снимался актёр:", self
        )
        caption.setObjectName("sectionTitle")
        layout.addWidget(caption)

        self.films_list = QListWidget(self)
        self.films_list.setObjectName("castList")
        self.films_list.setIconSize(QSize(76, 112))
        self.films_list.setSpacing(6)
        films = self.movie_repository.get_actor_films(person_id)
        for film in films:
            rating = (
                f"★ {film.own_rating:.1f}"
                if film.own_rating is not None
                else "★ —"
            )
            year = str(film.year) if film.year is not None else "—"
            item = QListWidgetItem(
                QIcon(self.image_cache.get_poster(film.poster_path, 76, 112)),
                f"{film.title_ru} ({year})  ·  {rating}",
            )
            item.setData(Qt.ItemDataRole.UserRole, film.id)
            item.setToolTip("Двойной клик — открыть карточку фильма")
            self.films_list.addItem(item)
        if not films:
            empty = QListWidgetItem("В каталоге нет фильмов с этим актёром")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.films_list.addItem(empty)
        layout.addWidget(self.films_list, 1)

        hint = QLabel("Двойной клик по фильму открывает его карточку.", self)
        hint.setObjectName("hintLabel")
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close_button = QPushButton("Закрыть", self)
        close_button.setObjectName("secondaryButton")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        self.films_list.itemDoubleClicked.connect(self._open_movie)

    def _open_movie(self, item: QListWidgetItem) -> None:
        movie_id = item.data(Qt.ItemDataRole.UserRole)
        if movie_id is None:
            return
        from app.ui.movie_dialog import MovieDialog

        dialog = MovieDialog(
            int(movie_id),
            self.movie_repository,
            self.user_repository,
            self.image_cache,
            parent=self,
        )
        dialog.exec()
