"""Панель фильтров (жанр, год, рейтинг и т.п.)."""
from __future__ import annotations

from PySide6.QtCore import QStringListModel, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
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
        layout.setContentsMargins(18, 20, 18, 20)
        layout.setSpacing(14)

        title = QLabel("Фильтры", self)
        title.setObjectName("panelTitle")
        layout.addWidget(title)

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Название фильма...")
        self.search_edit.setClearButtonEnabled(True)
        layout.addWidget(self._field("Поиск по названию", self.search_edit))

        self.genre_combo = QComboBox(self)
        self.genre_combo.addItem("Все жанры", None)
        for genre in self._repository.get_genres():
            self.genre_combo.addItem(genre.name, genre.id)
        layout.addWidget(self._field("Жанр", self.genre_combo))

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

        self.rating_spin = QDoubleSpinBox(self)
        self.rating_spin.setRange(0.0, 10.0)
        self.rating_spin.setDecimals(1)
        self.rating_spin.setSingleStep(0.1)
        self.rating_spin.setSpecialValueText("Любой")
        self.rating_spin.setValue(0.0)
        layout.addWidget(self._field("Минимальный рейтинг", self.rating_spin))

        self.actor_edit = QLineEdit(self)
        self.actor_edit.setPlaceholderText("Начните вводить имя...")
        self.actor_edit.setClearButtonEnabled(True)
        self.actor_completer = QCompleter(self._actor_model, self)
        self.actor_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.actor_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.actor_completer.setCompletionMode(
            QCompleter.CompletionMode.PopupCompletion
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

        self.search_edit.textChanged.connect(self._emit)
        self.genre_combo.currentIndexChanged.connect(self._emit)
        self.year_from_spin.valueChanged.connect(self._emit)
        self.year_to_spin.valueChanged.connect(self._emit)
        self.rating_spin.valueChanged.connect(self._emit)
        self.sort_combo.currentIndexChanged.connect(self._emit)
        self.favorites_checkbox.stateChanged.connect(self._emit)
        self.reset_button.clicked.connect(self.reset_filters)
        self.actor_edit.textEdited.connect(self._on_actor_text_edited)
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

    def _make_year_spin(self) -> QSpinBox:
        spin = QSpinBox(self)
        _, max_year = self._repository.get_years_range()
        spin.setRange(0, max(max_year, 2100) + 1)
        spin.setSpecialValueText("Любой")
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

    def _on_actor_activated(self, label: str) -> None:
        person = self._actor_map.get(label)
        if person is None:
            return
        self._actor_id = person.id
        self.actor_edit.setText(label)
        self.filtersChanged.emit()

    def reset_filters(self) -> None:
        self._resetting = True
        try:
            self.search_edit.clear()
            self.genre_combo.setCurrentIndex(0)
            self.year_from_spin.setValue(0)
            self.year_to_spin.setValue(0)
            self.rating_spin.setValue(0.0)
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
        rating = round(self.rating_spin.value(), 1)
        return MovieFilter(
            query=self.search_edit.text().strip(),
            genre_id=self.genre_combo.currentData(),
            year_from=self.year_from_spin.value() or None,
            year_to=self.year_to_spin.value() or None,
            min_rating=rating if rating > 0 else None,
            actor_id=self._actor_id,
            sort=self.sort_combo.currentData() or DEFAULT_SORT,
            page=page,
            limit=limit,
            favorites_only=self.favorites_checkbox.isChecked(),
        )
