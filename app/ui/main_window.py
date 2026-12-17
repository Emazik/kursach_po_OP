"""Главное окно приложения."""
from __future__ import annotations

from dataclasses import replace
from math import ceil

from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.models.dataclasses import MovieFilter
from app.models.repository import MovieRepository
from app.models.user_repository import UserRepository
from app.services.image_cache import ImageCache
from app.ui.filter_panel import FilterPanel
from app.ui.movie_card import MovieCardWidget
from app.ui.movie_dialog import MovieDialog


class MainWindow(QMainWindow):
    """Главное окно: каталог, фильтры, пагинация и переход к карточкам."""

    PAGE_SIZE = 24
    GRID_COLUMNS = 4
    GRID_ROWS = 6

    def __init__(
        self,
        movie_repository: MovieRepository | None = None,
        user_repository: UserRepository | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._owns_movie_repository = movie_repository is None
        self._owns_user_repository = user_repository is None
        self.movie_repository = movie_repository or MovieRepository()
        self.user_repository = user_repository or UserRepository()
        self.image_cache = ImageCache()

        self.current_page = 1
        self.total_pages = 1
        self.total_films = 0
        self._grid_columns = self.GRID_COLUMNS
        self._page_size = self.PAGE_SIZE
        self._configured_columns = 0

        self.setWindowTitle("Топ-500 фильмов")
        self.resize(1340, 880)
        self.setMinimumSize(1120, 720)
        self._setup_ui()
        self._refresh()

    # ------------------------------------------------------------------
    # Построение интерфейса
    # ------------------------------------------------------------------
    def _setup_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("centralWidget")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.filter_panel = FilterPanel(self.movie_repository, central)
        root.addWidget(self.filter_panel)

        content = QWidget(central)
        content.setObjectName("contentArea")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(24, 20, 24, 16)
        content_layout.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("Каталог фильмов", content)
        title.setObjectName("pageTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.count_label = QLabel("", content)
        self.count_label.setObjectName("countLabel")
        header.addWidget(self.count_label)
        content_layout.addLayout(header)

        self.scroll_area = QScrollArea(content)
        self.scroll_area.setObjectName("catalogScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        grid_host = QWidget(self.scroll_area)
        grid_host.setObjectName("catalogHost")
        self.grid = QGridLayout(grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(16)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll_area.setWidget(grid_host)
        self.scroll_area.viewport().installEventFilter(self)
        content_layout.addWidget(self.scroll_area, 1)

        pager = QHBoxLayout()
        self.prev_button = QPushButton("← Назад", content)
        self.prev_button.setObjectName("pagerButton")
        self.prev_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_button = QPushButton("Вперёд →", content)
        self.next_button.setObjectName("pagerButton")
        self.next_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.page_label = QLabel("Страница 1 из 1", content)
        self.page_label.setObjectName("pageLabel")
        pager.addWidget(self.prev_button)
        pager.addStretch(1)
        pager.addWidget(self.page_label)
        pager.addStretch(1)
        pager.addWidget(self.next_button)
        content_layout.addLayout(pager)

        root.addWidget(content, 1)

        self.filter_panel.filtersChanged.connect(self._on_filters_changed)
        self.prev_button.clicked.connect(self._previous_page)
        self.next_button.clicked.connect(self._next_page)
        QTimer.singleShot(0, self._sync_columns)

    # ------------------------------------------------------------------
    # Загрузка и отображение каталога
    # ------------------------------------------------------------------
    def _on_filters_changed(self) -> None:
        self.current_page = 1
        self._refresh()

    def _previous_page(self) -> None:
        if self.current_page > 1:
            self.current_page -= 1
            self._refresh()

    def _next_page(self) -> None:
        if self.current_page < self.total_pages:
            self.current_page += 1
            self._refresh()

    def _clear_grid(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    @staticmethod
    def columns_for_width(width: int, card_width: int, spacing: int) -> int:
        """Сколько карточек помещается в строку при заданной ширине."""
        if width <= 0:
            return 1
        return max(1, (int(width) + int(spacing)) // (int(card_width) + int(spacing)))

    def _compute_columns(self) -> int:
        width = self.scroll_area.viewport().width()
        if width <= 0:
            width = self.scroll_area.width()
        return self.columns_for_width(
            width, MovieCardWidget.CARD_WIDTH, self.grid.horizontalSpacing()
        )

    def _sync_columns(self) -> None:
        """Подстроить число колонок и размер страницы под ширину окна."""
        columns = max(1, self._compute_columns())
        if columns == self._grid_columns:
            return
        self._grid_columns = columns
        self._page_size = columns * self.GRID_ROWS
        self._refresh()

    def _apply_column_stretch(self, columns: int) -> None:
        for column in range(max(self._configured_columns, columns)):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)
        self._configured_columns = columns

    def eventFilter(self, obj, event) -> bool:  # type: ignore[override]
        if obj is self.scroll_area.viewport() and event.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self._sync_columns)
        return super().eventFilter(obj, event)

    def _show_catalog_error(self, error: Exception) -> None:
        self._clear_grid()
        self._apply_column_stretch(self._grid_columns)
        self.count_label.setText("Найдено фильмов: 0")
        self.page_label.setText("Страница 1 из 1")
        self.prev_button.setEnabled(False)
        self.next_button.setEnabled(False)
        message = QLabel(
            "Не удалось загрузить каталог фильмов.\n"
            "Проверьте наличие data/movies.db.\n\n"
            f"Ошибка: {error}",
            self.scroll_area,
        )
        message.setObjectName("emptyState")
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        message.setWordWrap(True)
        message.setMinimumHeight(220)
        self.grid.addWidget(message, 0, 0, 1, self._grid_columns)

    def _refresh(self) -> None:
        try:
            filters: MovieFilter = self.filter_panel.build_filter(
                page=self.current_page, limit=self._page_size
            )
            favorites_only = filters.favorites_only
            base = replace(filters, favorites_only=False)
            favorite_ids = self.user_repository.get_favorite_ids()

            if favorites_only:
                total_all = self.movie_repository.count_movies(base)
                if total_all:
                    all_cards = self.movie_repository.get_movies(
                        replace(base, page=1, limit=total_all)
                    )
                    matching = [card for card in all_cards if card.id in favorite_ids]
                else:
                    matching = []
                total = len(matching)
                pages = max(1, ceil(total / self._page_size))
                self.current_page = min(max(1, self.current_page), pages)
                start = (self.current_page - 1) * self._page_size
                movies = matching[start : start + self._page_size]
            else:
                total = self.movie_repository.count_movies(base)
                pages = max(1, ceil(total / self._page_size))
                self.current_page = min(max(1, self.current_page), pages)
                if total:
                    movies = self.movie_repository.get_movies(
                        replace(base, page=self.current_page)
                    )
                else:
                    movies = []
        except Exception as exc:  # pragma: no cover - защита от ошибок БД
            self._show_catalog_error(exc)
            return

        self.total_films = total
        self.total_pages = pages
        self.count_label.setText(f"Найдено фильмов: {total}")
        self.page_label.setText(
            f"Страница {self.current_page} из {self.total_pages}"
        )
        self.prev_button.setEnabled(self.current_page > 1)
        self.next_button.setEnabled(self.current_page < self.total_pages)

        self._clear_grid()
        self._apply_column_stretch(self._grid_columns)
        if not movies:
            empty = QLabel(
                "Ничего не найдено.\nИзмените параметры поиска или сбросьте фильтры.",
                self.scroll_area,
            )
            empty.setObjectName("emptyState")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setMinimumHeight(220)
            self.grid.addWidget(empty, 0, 0, 1, self._grid_columns)
            return

        for index, movie in enumerate(movies):
            card = MovieCardWidget(
                movie,
                self.user_repository.get_rating(movie.id),
                movie.id in favorite_ids,
                self.image_cache,
            )
            card.clicked.connect(self._open_movie)
            card.favoriteToggled.connect(self._on_favorite_toggled)
            self.grid.addWidget(
                card,
                index // self._grid_columns,
                index % self._grid_columns,
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            )

    # ------------------------------------------------------------------
    # Действия пользователя
    # ------------------------------------------------------------------
    def _open_movie(self, movie_id: int) -> None:
        dialog = MovieDialog(
            movie_id,
            self.movie_repository,
            self.user_repository,
            self.image_cache,
            parent=self,
        )
        dialog.exec()
        self._refresh()

    def _on_favorite_toggled(self, movie_id: int, is_favorite: bool) -> None:
        try:
            if is_favorite:
                self.user_repository.add_favorite(movie_id)
            else:
                self.user_repository.remove_favorite(movie_id)
        except Exception as exc:  # pragma: no cover - защита от ошибок БД
            QMessageBox.warning(
                self, "Ошибка", f"Не удалось изменить избранное:\n{exc}"
            )
        if self.filter_panel.favorites_checkbox.isChecked():
            self._refresh()

    def refresh(self) -> None:
        """Перечитать каталог (удобно для тестов и внешних вызовов)."""
        self._refresh()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self._owns_movie_repository:
            self.movie_repository.close()
        if self._owns_user_repository:
            self.user_repository.close()
        super().closeEvent(event)
