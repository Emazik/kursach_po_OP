"""Тесты фильтрации, сортировки и пагинации каталога."""
from __future__ import annotations

import pytest

from app.models.dataclasses import MovieFilter


def titles(repo, **kwargs) -> list[str]:
    return [movie.title_ru for movie in repo.get_movies(MovieFilter(**kwargs))]


def genre_id(repo, name: str) -> int:
    return next(genre.id for genre in repo.get_genres() if genre.name == name)


def test_default_order_by_own_rating_desc_nulls_last(repo):
    assert titles(repo) == ["Начало", "Матрица", "Джентльмены", "Без рейтинга"]


def test_search_by_russian_title_is_case_insensitive(repo):
    assert titles(repo, query="МАТРИЦА") == ["Матрица"]
    assert titles(repo, query="  матРиЦа  ") == ["Матрица"]
    assert titles(repo, query="матри") == ["Матрица"]


def test_search_by_original_title(repo):
    assert titles(repo, query="inception") == ["Начало"]
    assert titles(repo, query="THE MATRIX") == ["Матрица"]


def test_like_special_characters_are_escaped(repo):
    assert titles(repo, query="%") == []
    assert titles(repo, query="_") == []


def test_genre_filter(repo):
    assert titles(repo, genre_id=genre_id(repo, "Фантастика")) == [
        "Начало",
        "Матрица",
    ]
    assert titles(repo, genre_id=genre_id(repo, "Драма")) == [
        "Матрица",
        "Без рейтинга",
    ]


def test_year_filters(repo):
    assert set(titles(repo, year_from=2010)) == {"Начало", "Джентльмены", "Без рейтинга"}
    assert set(titles(repo, year_to=1999)) == {"Матрица"}
    assert titles(repo, year_from=2010, year_to=2010) == ["Начало"]


def test_min_rating(repo):
    assert titles(repo, min_rating=8.0) == ["Начало", "Матрица"]
    assert titles(repo, min_rating=8.8) == ["Начало"]


def test_actor_filter(repo):
    assert titles(repo, actor_id=1) == ["Начало", "Матрица"]
    assert titles(repo, actor_id=2) == ["Матрица"]
    assert titles(repo, actor_id=999) == []


def test_sort_title_asc(repo):
    assert titles(repo, sort="title_asc") == [
        "Без рейтинга",
        "Джентльмены",
        "Матрица",
        "Начало",
    ]


def test_sort_by_kp_rating_desc(repo):
    assert titles(repo, sort="kp_rating_desc") == [
        "Начало",
        "Матрица",
        "Джентльмены",
        "Без рейтинга",
    ]


def test_sort_year_desc(repo):
    assert titles(repo, sort="year_desc") == [
        "Без рейтинга",
        "Джентльмены",
        "Начало",
        "Матрица",
    ]


def test_pagination_and_count(repo):
    assert titles(repo, page=1, limit=2) == ["Начало", "Матрица"]
    assert titles(repo, page=2, limit=2) == ["Джентльмены", "Без рейтинга"]
    assert titles(repo, page=3, limit=2) == []
    assert repo.count_movies(MovieFilter()) == 4
    assert repo.count_movies(MovieFilter(page=2, limit=2)) == 4
    assert repo.count_movies(MovieFilter(query="матрица")) == 1
    assert repo.count_movies(MovieFilter(year_from=2010)) == 3


def test_combined_filters(repo):
    result = titles(
        repo,
        query="мат",
        genre_id=genre_id(repo, "Фантастика"),
        year_from=1990,
        year_to=2000,
        min_rating=8.0,
        actor_id=1,
        sort="year_asc",
    )
    assert result == ["Матрица"]


def test_favorites_only_is_ignored_by_repository(repo):
    assert titles(repo, favorites_only=True) == titles(repo)


def test_invalid_filters_raise(repo):
    with pytest.raises(ValueError):
        repo.get_movies(MovieFilter(page=0))
    with pytest.raises(ValueError):
        repo.count_movies(MovieFilter(page=0))
    with pytest.raises(ValueError):
        repo.get_movies(MovieFilter(limit=0))
    with pytest.raises(ValueError):
        repo.get_movies(MovieFilter(sort="unknown"))
    with pytest.raises(ValueError):
        repo.count_movies(MovieFilter(sort="unknown"))
