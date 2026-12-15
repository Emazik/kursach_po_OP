"""Общие фикстуры тестов ядра данных."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.models.database import create_database
from app.models.repository import MovieRepository


def seed_database(conn) -> None:
    """Небольшой набор данных для тестов репозитория и фильтров."""
    conn.executemany(
        "INSERT INTO genres (id, name) VALUES (?, ?)",
        [(1, "Фантастика"), (2, "Драма"), (3, "Комедия")],
    )
    conn.executemany(
        "INSERT INTO people (id, name_ru, name_en, imdb_id, kinopoisk_id) "
        "VALUES (?, ?, ?, ?, ?)",
        [
            (1, "Иван Петров", "Ivan Petrov", "nm0000001", 1001),
            (2, "Анна Сидорова", "Anna Sidorova", "nm0000002", 1002),
            (3, "Пётр Смирнов", "Petr Smirnov", "nm0000003", 1003),
        ],
    )
    conn.executemany(
        "INSERT INTO movies ("
        "id, title_ru, title_original, year, description, poster_path, "
        "trailer_youtube_id, kinopoisk_id, imdb_id, kp_rating, kp_votes, "
        "imdb_rating, imdb_votes, own_rating, runtime_minutes, slug, updated_at"
        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                1, "Матрица", "The Matrix", 1999, "Описание Матрицы",
                "posters/tt0133093.jpg", "vKQi3bBA1y8", 301, "tt0133093",
                8.5, 500000, 8.7, 2000000, 8.6, 136, "matritsa",
                "2026-01-01T00:00:00",
            ),
            (
                2, "Начало", "Inception", 2010, "Описание Начала",
                "posters/tt1375666.jpg", "YoHD9XEInc0", 447301, "tt1375666",
                8.8, 900000, 8.8, 2500000, 8.8, 148, "nachalo",
                "2026-01-01T00:00:00",
            ),
            (
                3, "Джентльмены", "The Gentlemen", 2019, "Описание",
                "posters/tt8367814.jpg", "Ify9S7hj480", 1143242, "tt8367814",
                7.8, 300000, 7.8, 400000, 7.8, 113, "dzhentlmeny",
                "2026-01-01T00:00:00",
            ),
            (
                4, "Без рейтинга", "No Rating", 2020, "Описание",
                None, None, None, "tt9999999",
                None, None, None, None, None, None, "bez-reytinga",
                "2026-01-01T00:00:00",
            ),
        ],
    )
    conn.executemany(
        "INSERT INTO movie_genres (movie_id, genre_id) VALUES (?, ?)",
        [(1, 1), (1, 2), (2, 1), (3, 3), (4, 2)],
    )
    conn.executemany(
        "INSERT INTO movie_cast (movie_id, person_id, character_name, ordering) "
        "VALUES (?, ?, ?, ?)",
        [
            (1, 1, "Нео", 1),
            (1, 2, "Тринити", 2),
            (2, 1, "Дом Кобб", 1),
            (3, 3, "Майкл Пирсон", 1),
        ],
    )
    conn.commit()


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "test_movies.db"
    conn = create_database(path)
    seed_database(conn)
    conn.close()
    return path


@pytest.fixture()
def repo(db_path: Path):
    with MovieRepository(db_path) as repository:
        yield repository
