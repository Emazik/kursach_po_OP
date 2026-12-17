"""Панель фильтров (жанры, год, поиск по актёру и сортировка)."""
from __future__ import annotations

from PySide6.QtCore import QStringListModel, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.models.dataclasses import DEFAULT_SORT, MovieFilter, Person
from app.models.repository import MovieRepository
from app.services.search_service import normalize_text

SORT_OPTIONS: tuple[tuple[str, str], ...] = (
    ("По рейтингу сайта", "own_rating_desc"),
    ("По рейтингу Кинопоиска", "kp_rating_desc"),
    ("По рейтингу IMDb", "imdb_rating_desc"),
    ("По названию (А-Я)", "title_asc"),
    ("По названию (Я-А)", "title_desc"),
    ("По году (сначала новые)", "year_desc"),
    ("По году (сначала старые)", "year_asc"),
)


class YearSpinBox(QSpinBox):
    """SpinBox с текстом «Любой», который исчезает при клике/фокусе."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSpecialValueText("Любой")
        self.setKeyboardTracking(False)

    def _clear_placeholder(self) -> None:
        if self.value() == self.minimum() and self.specialValueText():
            self.lineEdit().clear()

    def restore_placeholder(self) -> None:
        if self.value() == self.minimum() and self.specialValueText():
            self.lineEdit().setText(self.specialValueText())

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if self.lineEdit().geometry().contains(pos):
                self._clear_placeholder()

    def focusInEvent(self, event) -> None:  # type: ignore[override]
        super().focusInEvent(event)
        self._clear_placeholder()

    def focusOutEvent(self, event) -> None:  # type: ignore[override]
        super().focusOutEvent(event)
        self.restore_placeholder()


class FilterPanel(QWidget):
    """Левая панель фильтров каталога."""

    filtersChanged = Signal()

    def __init__(self, repository: MovieRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._repository = repository
        self._actor_id: int | None = None
        self._actor_map: dict[str, Person] = {}
        self._actor_model = QStringListModel(self)
        self._resetting = False

        self.setObjectName("filterPanel")
        self.setFixedWidth(280)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        title = QLabel("Фильтры", self)
        title.setObjectName("panelTitle")
        layout.addWidget(title)

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Название фильма...")
        self.search_edit.setClearButtonEnabled(True)
        layout.addWidget(self._field("Поиск по названию", self.search_edit))

        # Множественный выбор жанров галочками.
        self.genre_list = QListWidget(self)
        self.genre_list.setObjectName("genreList")
        self.genre_list.setFixedHeight(132)
        self.genre_list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.genre_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.genre_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        for genre in self._repository.get_genres():
            item = QListWidgetItem(genre.name)
            item.setData(Qt.ItemDataRole.UserRole, genre.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.genre_list.addItem(item)
        layout.addWidget(self._field("Жанры (можно несколько)", self.genre_list))

        self.year_from_spin = self._make_year_spin()
        self.year_to_spin = self._make_year_spin()
        years_host = QWidget(self)
        years_layout = QHBoxLayout(years_host)
        years_layout.setContentsMargins(0, 0, 0, 0)
        years_layout.setSpacing(6)
        years_layout.addWidget(QLabel("с", years_host))
        years_layout.addWidget(self.year_from_spin, 1)
        years_layout.addWidget(QLabel("по", years_host))
        years_layout.addWidget(self.year_to_spin, 1)
        layout.addWidget(self._field("Год выпуска", years_host))

        self.actor_edit = QLineEdit(self)
        self.actor_edit.setPlaceholderText("Начните вводить имя...")
        self.actor_edit.setClearButtonEnabled(True)
        self.actor_completer = QCompleter(self._actor_model, self)
        self.actor_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.actor_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.actor_completer.setCompletionMode(
            QCompleter.CompletionMode.PopupCompletion
        )
        # Popup QCompleter не наследует тему QSS должным образом: задаём
        # белый фон и чёрный шрифт явно, чтобы подсказки были хорошо видны.
        self.actor_completer.popup().setStyleSheet(
            "QListView { background-color: #ffffff; color: #000000; "
            "border: 1px solid #343a48; outline: 0; }"
            "QListView::item { color: #000000; padding: 4px 6px; }"
            "QListView::item:selected { background: #dbeafe; color: #000000; }"
        )
        self.actor_edit.setCompleter(self.actor_completer)
        layout.addWidget(self._field("Поиск по актёру", self.actor_edit))

        self.sort_combo = QComboBox(self)
        for label, value in SORT_OPTIONS:
            self.sort_combo.addItem(label, value)
        layout.addWidget(self._field("Сортировка", self.sort_combo))

        self.favorites_checkbox = QCheckBox("Только избранное", self)
        self.favorites_checkbox.setObjectName("favoritesCheckbox")
        layout.addWidget(self.favorites_checkbox)

        self.reset_button = QPushButton("Сбросить фильтры", self)
        self.reset_button.setObjectName("secondaryButton")
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.reset_button)
        layout.addStretch(1)

        self.genre_list.itemChanged.connect(self._emit)
        self.search_edit.textChanged.connect(self._emit)
        self.year_from_spin.valueChanged.connect(self._emit)
        self.year_to_spin.valueChanged.connect(self._emit)
        self.sort_combo.currentIndexChanged.connect(self._emit)
        self.favorites_checkbox.stateChanged.connect(self._emit)
        self.reset_button.clicked.connect(self.reset_filters)
        self.actor_edit.textEdited.connect(self._on_actor_text_edited)
        self.actor_edit.textChanged.connect(self._on_actor_text_changed)
        self.actor_completer.activated[str].connect(self._on_actor_activated)

    # ------------------------------------------------------------------
    # Внутренние помощники
    # ------------------------------------------------------------------
    def _field(self, caption: str, widget: QWidget) -> QWidget:
        host = QWidget(self)
        box = QVBoxLayout(host)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        label = QLabel(caption, host)
        label.setObjectName("fieldLabel")
        box.addWidget(label)
        box.addWidget(widget)
        return host

    def _make_year_spin(self) -> YearSpinBox:
        spin = YearSpinBox(self)
        _, max_year = self._repository.get_years_range()
        spin.setRange(0, max(max_year, 2100) + 1)
        spin.setValue(0)
        return spin

    def _emit(self, *_args) -> None:
        if not self._resetting:
            self.filtersChanged.emit()

    def _on_actor_text_edited(self, text: str) -> None:
        normalized = normalize_text(text)
        old_actor_id = self._actor_id
        self._actor_map.clear()

        if not normalized:
            self._actor_id = None
            self._actor_model.setStringList([])
        else:
            people = self._repository.search_actors(text)[:20]
            labels: list[str] = []
            for person in people:
                label = person.name_ru
                if person.name_en:
                    label = f"{label} ({person.name_en})"
                if label in self._actor_map:
                    label = f"{label} [{person.id}]"
                self._actor_map[label] = person
                labels.append(label)
            self._actor_model.setStringList(labels)

            exact = [
                person
                for person in people
                if normalize_text(person.name_ru) == normalized
                or (
                    person.name_en is not None
                    and normalize_text(person.name_en) == normalized
                )
            ]
            if exact:
                self._actor_id = exact[0].id
            elif len(people) == 1:
                self._actor_id = people[0].id
            else:
                self._actor_id = None

        if self._actor_id != old_actor_id:
            self.filtersChanged.emit()
        if text.strip() and self._actor_model.stringList():
            self.actor_completer.complete()

    def _on_actor_text_changed(self, text: str) -> None:
        """Сбросить выбранного актёра при очистке поля (в т.ч. кнопкой ×)."""
        if self._resetting or text.strip():
            return
        if self._actor_id is not None or self._actor_map:
            self._actor_id = None
            self._actor_map.clear()
            self._actor_model.setStringList([])
            self.filtersChanged.emit()

    def _on_actor_activated(self, label: str) -> None:
        person = self._actor_map.get(label)
        if person is None:
            return
        self._actor_id = person.id
        self.actor_edit.setText(label)
        self.filtersChanged.emit()

    def selected_genre_ids(self) -> tuple[int, ...]:
        result: list[int] = []
        for row in range(self.genre_list.count()):
            item = self.genre_list.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                genre_id = item.data(Qt.ItemDataRole.UserRole)
                if genre_id is not None:
                    result.append(int(genre_id))
        return tuple(sorted(result))

    def reset_filters(self) -> None:
        self._resetting = True
        try:
            self.search_edit.clear()
            for row in range(self.genre_list.count()):
                self.genre_list.item(row).setCheckState(Qt.CheckState.Unchecked)
            self.year_from_spin.setValue(0)
            self.year_to_spin.setValue(0)
            self.year_from_spin.restore_placeholder()
            self.year_to_spin.restore_placeholder()
            self.sort_combo.setCurrentIndex(0)
            self.favorites_checkbox.setChecked(False)
            self.actor_edit.clear()
            self._actor_model.setStringList([])
            self._actor_map.clear()
            self._actor_id = None
        finally:
            self._resetting = False
        self.filtersChanged.emit()

    # ------------------------------------------------------------------
    # Публичный интерфейс
    # ------------------------------------------------------------------
    def selected_actor_id(self) -> int | None:
        return self._actor_id

    def build_filter(self, *, page: int = 1, limit: int = 50) -> MovieFilter:
        return MovieFilter(
            query=self.search_edit.text().strip(),
            genre_id=None,
            genre_ids=self.selected_genre_ids(),
            year_from=self.year_from_spin.value() or None,
            year_to=self.year_to_spin.value() or None,
            min_rating=None,
            actor_id=self._actor_id,
            sort=self.sort_combo.currentData() or DEFAULT_SORT,
            page=page,
            limit=limit,
            favorites_only=self.favorites_checkbox.isChecked(),
        )
