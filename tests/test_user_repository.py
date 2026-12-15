"""Тесты пользовательской БД (избранное, оценки) — владелец Разработчик 2."""
from __future__ import annotations

import pytest

from app.models.user_repository import UserRepository


@pytest.fixture()
def user_repo(tmp_path):
    repo = UserRepository(tmp_path / "user.db")
    try:
        yield repo
    finally:
        repo.close()


def test_empty_state(user_repo):
    assert user_repo.get_favorite_ids() == set()
    assert user_repo.is_favorite(1) is False
    assert user_repo.get_rating(1) is None


def test_add_and_remove_favorite(user_repo):
    user_repo.add_favorite(1)
    user_repo.add_favorite(2)
    assert user_repo.is_favorite(1) is True
    assert user_repo.get_favorite_ids() == {1, 2}

    user_repo.remove_favorite(1)
    assert user_repo.is_favorite(1) is False
    assert user_repo.get_favorite_ids() == {2}

    # Повторное добавление/удаление идемпотентно.
    user_repo.add_favorite(2)
    user_repo.remove_favorite(2)
    user_repo.remove_favorite(2)
    assert user_repo.get_favorite_ids() == set()


def test_favorites_persist_between_instances(tmp_path):
    db_path = tmp_path / "user.db"
    first = UserRepository(db_path)
    first.add_favorite(1)
    first.set_rating(1, 9)
    first.close()

    second = UserRepository(db_path)
    try:
        assert second.is_favorite(1) is True
        assert second.get_rating(1) == 9
    finally:
        second.close()


def test_rating_set_update_and_clear(user_repo):
    assert user_repo.get_rating(1) is None
    user_repo.set_rating(1, 7)
    assert user_repo.get_rating(1) == 7
    user_repo.set_rating(1, 10)
    assert user_repo.get_rating(1) == 10
    user_repo.clear_rating(1)
    assert user_repo.get_rating(1) is None
    # Очистка отсутствующей оценки не является ошибкой.
    user_repo.clear_rating(1)


def test_rating_and_favorite_are_independent(user_repo):
    user_repo.add_favorite(3)
    user_repo.set_rating(3, 6)
    assert user_repo.is_favorite(3) is True
    assert user_repo.get_rating(3) == 6
    user_repo.remove_favorite(3)
    assert user_repo.get_rating(3) == 6
    user_repo.clear_rating(3)
    assert user_repo.is_favorite(3) is False


@pytest.mark.parametrize("score", [0, -1, 11, 100])
def test_invalid_rating_raises(user_repo, score):
    with pytest.raises(ValueError):
        user_repo.set_rating(1, score)
    assert user_repo.get_rating(1) is None


@pytest.mark.parametrize("score", [True, False, 5.0, "5"])
def test_invalid_rating_types_raise(user_repo, score):
    with pytest.raises(ValueError):
        user_repo.set_rating(1, score)


@pytest.mark.parametrize("movie_id", [0, -1, True, "1"])
def test_invalid_movie_id_raises(user_repo, movie_id):
    with pytest.raises(ValueError):
        user_repo.add_favorite(movie_id)
    with pytest.raises(ValueError):
        user_repo.is_favorite(movie_id)
    with pytest.raises(ValueError):
        user_repo.set_rating(movie_id, 5)


def test_context_manager(tmp_path):
    db_path = tmp_path / "user.db"
    with UserRepository(db_path) as repo:
        repo.add_favorite(4)
        assert repo.get_favorite_ids() == {4}
    # После закрытия соединения файл остаётся валидной базой.
    with UserRepository(db_path) as reopened:
        assert reopened.get_favorite_ids() == {4}
