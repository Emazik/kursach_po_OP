"""Smoke-тесты интерфейса PySide6 (запускаются без показа окон)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from app.models.repository import MovieRepository
from app.models.user_repository import UserRepository
from app.services.image_cache import ImageCache
from app.ui.actor_dialog import ActorDialog
from app.ui.filter_panel import FilterPanel
from app.ui.main_window import MainWindow
from app.ui.movie_card import MovieCardWidget
from app.ui.movie_dialog import MovieDialog


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def _cards(window: MainWindow) -> list[MovieCardWidget]:
    return window.findChildren(MovieCardWidget)


def test_responsive_grid_columns():
    assert MainWindow.columns_for_width(1000, 198, 16) == 4
    assert MainWindow.columns_for_width(1500, 198, 16) == 7
    assert MainWindow.columns_for_width(0, 198, 16) == 1


def test_filter_panel_build_filter(qapp, db_path):
    with MovieRepository(db_path) as movie_repo:
        panel = FilterPanel(movie_repo)
        panel.search_edit.setText("матрица")
        for row in range(panel.genre_list.count()):
            item = panel.genre_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) in (1, 3):
                item.setCheckState(Qt.CheckState.Checked)
        panel.sort_combo.setCurrentIndex(
            panel.sort_combo.findData("year_desc")
        )
        panel.year_from_spin.setValue(1990)
        panel.year_to_spin.setValue(2000)
        panel.favorites_checkbox.setChecked(True)

        filters = panel.build_filter(page=2, limit=10)
        assert filters.query == "матрица"
        assert filters.genre_id is None
        assert filters.genre_ids == (1, 3)
        assert filters.min_rating is None
        assert filters.sort == "year_desc"
        assert filters.year_from == 1990
        assert filters.year_to == 2000
        assert filters.page == 2
        assert filters.limit == 10
        assert filters.favorites_only is True
        assert "#000000" in panel.actor_completer.popup().styleSheet()

        # При клике по «Любой» текст исчезает, чтобы можно было сразу ввести год.
        spin = panel.year_from_spin
        spin.setValue(0)
        spin.restore_placeholder()
        assert spin.lineEdit().text() == "Любой"
        panel.show()
        qapp.processEvents()
        QTest.mouseClick(spin.lineEdit(), Qt.MouseButton.LeftButton)
        assert spin.lineEdit().text() == ""

        panel.reset_button.click()
        reset = panel.build_filter()
        assert reset.query == ""
        assert reset.genre_id is None
        assert reset.genre_ids == ()
        assert reset.year_from is None
        assert reset.year_to is None
        assert reset.min_rating is None
        assert reset.actor_id is None
        assert reset.sort == "own_rating_desc"
        assert reset.favorites_only is False
        assert spin.lineEdit().text() == "Любой"


def test_main_window_catalog_search_actor_and_favorites(qapp, db_path, tmp_path):
    movie_repo = MovieRepository(db_path)
    user_repo = UserRepository(tmp_path / "user.db")
    try:
        window = MainWindow(movie_repo, user_repo)
        assert len(_cards(window)) == 4
        assert window.count_label.text() == "Найдено фильмов: 4"

        # Поиск по названию.
        window.filter_panel.search_edit.setText("Матрица")
        qapp.processEvents()
        cards = _cards(window)
        assert [card.movie.title_ru for card in cards] == ["Матрица"]

        # Сброс фильтров.
        window.filter_panel.reset_button.click()
        qapp.processEvents()
        assert len(_cards(window)) == 4

        # Множественный выбор жанров: (1, 3) -> фильмы 1, 2, 3 (OR).
        for row in range(window.filter_panel.genre_list.count()):
            item = window.filter_panel.genre_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) in (1, 3):
                item.setCheckState(Qt.CheckState.Checked)
        qapp.processEvents()
        assert {card.movie.id for card in _cards(window)} == {1, 2, 3}
        window.filter_panel.reset_button.click()
        qapp.processEvents()
        assert len(_cards(window)) == 4

        # Поиск по актёру (Иван Петров снялся в «Начале» и «Матрице»).
        window.filter_panel.actor_edit.setText("Иван")
        window.filter_panel._on_actor_text_edited("Иван")
        qapp.processEvents()
        assert {card.movie.title_ru for card in _cards(window)} == {
            "Начало",
            "Матрица",
        }
        window.filter_panel.actor_edit.clear()
        qapp.processEvents()
        assert len(_cards(window)) == 4

        # Фильтр «Только избранное».
        window.filter_panel.reset_button.click()
        user_repo.add_favorite(1)
        window.filter_panel.favorites_checkbox.setChecked(True)
        qapp.processEvents()
        cards = _cards(window)
        assert [card.movie.id for card in cards] == [1]

        window.close()
    finally:
        movie_repo.close()
        user_repo.close()


def test_movie_dialog_favorite_and_rating(qapp, db_path, tmp_path, monkeypatch):
    class DummyTrailer(QWidget):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.video_id = None

        def set_trailer(self, youtube_id):
            self.video_id = youtube_id

    monkeypatch.setattr("app.ui.movie_dialog.TrailerWidget", DummyTrailer)

    movie_repo = MovieRepository(db_path)
    user_repo = UserRepository(tmp_path / "user.db")
    try:
        dialog = MovieDialog(1, movie_repo, user_repo, ImageCache())
        assert dialog.windowTitle() == "Матрица"
        assert dialog.favorite_button.isChecked() is False
        assert dialog.trailer_widget.video_id == "vKQi3bBA1y8"

        dialog.favorite_button.click()
        assert user_repo.is_favorite(1) is True
        assert "В избранном" in dialog.favorite_button.text()

        dialog.favorite_button.click()
        assert user_repo.is_favorite(1) is False

        index_8 = dialog.rating_combo.findData(8)
        assert index_8 >= 0
        dialog.rating_combo.setCurrentIndex(index_8)
        assert user_repo.get_rating(1) == 8

        dialog.rating_combo.setCurrentIndex(0)
        assert user_repo.get_rating(1) is None
        dialog.close()
    finally:
        movie_repo.close()
        user_repo.close()


def test_movie_dialog_missing_movie(qapp, db_path, tmp_path):
    movie_repo = MovieRepository(db_path)
    user_repo = UserRepository(tmp_path / "user.db")
    try:
        dialog = MovieDialog(999, movie_repo, user_repo, ImageCache())
        assert dialog.windowTitle() == "Фильм не найден"
        dialog.close()
    finally:
        movie_repo.close()
        user_repo.close()


def test_actor_dialog_filmography(qapp, db_path, tmp_path):
    movie_repo = MovieRepository(db_path)
    user_repo = UserRepository(tmp_path / "user.db")
    try:
        dialog = ActorDialog(movie_repo, user_repo, ImageCache(), 1)
        assert dialog.windowTitle() == "Актёр — Иван Петров"
        assert dialog.films_list.count() == 2
        dialog.close()
    finally:
        movie_repo.close()
        user_repo.close()


def test_image_cache_placeholder_and_memory_cache(qapp):
    cache = ImageCache()
    first = cache.get_poster(None, 80, 120)
    second = cache.get_poster(None, 80, 120)
    assert not first.isNull()
    assert first.width() == 80 and first.height() == 120
    assert first is second
    assert cache.resolve_poster_path(None) is None
