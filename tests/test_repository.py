"""Тесты MovieRepository на тестовой базе."""
from __future__ import annotations

import pytest

from app.models.dataclasses import MovieCard, MovieDetail, Person


def test_get_movie_detail(repo):
    movie = repo.get_movie(1)
    assert isinstance(movie, MovieDetail)
    assert movie.title_ru == "Матрица"
    assert movie.title_original == "The Matrix"
    assert movie.year == 1999
    assert movie.description == "Описание Матрицы"
    assert movie.poster_path == "posters/tt0133093.jpg"
    assert movie.trailer_youtube_id == "vKQi3bBA1y8"
    assert movie.kinopoisk_id == 301
    assert movie.imdb_id == "tt0133093"
    assert movie.kp_rating == pytest.approx(8.5)
    assert movie.kp_votes == 500000
    assert movie.imdb_rating == pytest.approx(8.7)
    assert movie.imdb_votes == 2000000
    assert movie.own_rating == pytest.approx(8.6)
    assert movie.runtime_minutes == 136
    assert movie.slug == "matritsa"
    assert movie.updated_at == "2026-01-01T00:00:00"
    assert movie.genres == ["Драма", "Фантастика"]
    assert [member.person.name_ru for member in movie.cast] == [
        "Иван Петров",
        "Анна Сидорова",
    ]
    assert movie.cast[0].character_name == "Нео"
    assert movie.cast[0].ordering == 1
    assert movie.cast[1].ordering == 2


def test_get_movie_missing(repo):
    assert repo.get_movie(999) is None


def test_get_genres(repo):
    genres = repo.get_genres()
    assert [genre.name for genre in genres] == ["Драма", "Комедия", "Фантастика"]
    assert all(isinstance(genre.id, int) for genre in genres)


def test_get_years_range(repo):
    assert repo.get_years_range() == (1999, 2020)


def test_search_actors(repo):
    assert [p.name_ru for p in repo.search_actors("иван")] == ["Иван Петров"]
    assert [p.name_ru for p in repo.search_actors("ИВАН")] == ["Иван Петров"]
    assert [p.name_ru for p in repo.search_actors("петр")] == [
        "Иван Петров",
        "Пётр Смирнов",
    ]
    assert [p.name_ru for p in repo.search_actors("SIDOROVA")] == ["Анна Сидорова"]
    assert repo.search_actors("") == []
    assert repo.search_actors("   ") == []
    assert repo.search_actors("нет такого") == []


def test_get_actor(repo):
    person = repo.get_actor(1)
    assert isinstance(person, Person)
    assert person.name_ru == "Иван Петров"
    assert person.name_en == "Ivan Petrov"
    assert person.imdb_id == "nm0000001"
    assert person.kinopoisk_id == 1001
    assert repo.get_actor(999) is None


def test_get_actor_films(repo):
    films = repo.get_actor_films(1)
    assert all(isinstance(film, MovieCard) for film in films)
    assert [film.title_ru for film in films] == ["Начало", "Матрица"]
    assert films[0].genres == ["Фантастика"]
    assert repo.get_actor_films(999) == []
