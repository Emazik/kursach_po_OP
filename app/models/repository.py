"""Репозиторий для чтения каталога фильмов из ``movies.db``.

Публичные методы и типы — контракт из ``docs/CONTRACTS.md``.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.models.database import get_connection
from app.models.dataclasses import (
    DEFAULT_SORT,
    VALID_SORTS,
    CastMember,
    Genre,
    MovieCard,
    MovieDetail,
    MovieFilter,
    Person,
)
from app.paths import get_movies_db_path
from app.services.search_service import escape_like, normalize_text

_SORT_ORDER: dict[str, str] = {
    "own_rating_desc": "m.own_rating IS NULL, m.own_rating DESC, normalize(m.title_ru) ASC, m.id ASC",
    "kp_rating_desc": "m.kp_rating IS NULL, m.kp_rating DESC, normalize(m.title_ru) ASC, m.id ASC",
    "imdb_rating_desc": "m.imdb_rating IS NULL, m.imdb_rating DESC, normalize(m.title_ru) ASC, m.id ASC",
    "title_asc": "normalize(m.title_ru) ASC, m.year IS NULL, m.year ASC, m.id ASC",
    "title_desc": "normalize(m.title_ru) DESC, m.year IS NULL, m.year ASC, m.id ASC",
    "year_desc": "m.year IS NULL, m.year DESC, normalize(m.title_ru) ASC, m.id ASC",
    "year_asc": "m.year IS NULL, m.year ASC, normalize(m.title_ru) ASC, m.id ASC",
}
assert tuple(_SORT_ORDER) == VALID_SORTS


class MovieRepository:
    """Запросы к каталогу фильмов."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_movies_db_path()
        self._conn: sqlite3.Connection = get_connection(self.db_path)

    # ------------------------------------------------------------------
    # Вспомогательные методы
    # ------------------------------------------------------------------
    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "MovieRepository":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    @staticmethod
    def _validate_filters(filters: MovieFilter) -> None:
        if filters.page < 1:
            raise ValueError("page должен быть >= 1")
        if filters.limit < 1:
            raise ValueError("limit должен быть >= 1")
        if filters.sort not in _SORT_ORDER:
            raise ValueError(
                f"Неизвестная сортировка {filters.sort!r}. "
                f"Допустимые: {', '.join(VALID_SORTS)}"
            )

    @staticmethod
    def _build_where(filters: MovieFilter) -> tuple[str, list[object]]:
        conditions: list[str] = []
        params: list[object] = []

        query = normalize_text(filters.query)
        if query:
            pattern = f"%{escape_like(query)}%"
            conditions.append(
                "(normalize(m.title_ru) LIKE ? ESCAPE '\\' "
                "OR normalize(m.title_original) LIKE ? ESCAPE '\\')"
            )
            params.extend([pattern, pattern])
        genre_ids: list[int] = []
        if filters.genre_id is not None:
            genre_ids.append(filters.genre_id)
        for genre_id in filters.genre_ids:
            if genre_id is not None and genre_id not in genre_ids:
                genre_ids.append(genre_id)
        if genre_ids:
            placeholders = ", ".join("?" for _ in genre_ids)
            conditions.append(
                "EXISTS (SELECT 1 FROM movie_genres mg "
                f"WHERE mg.movie_id = m.id AND mg.genre_id IN ({placeholders}))"
            )
            params.extend(genre_ids)
        if filters.year_from is not None:
            conditions.append("m.year >= ?")
            params.append(filters.year_from)
        if filters.year_to is not None:
            conditions.append("m.year <= ?")
            params.append(filters.year_to)
        if filters.min_rating is not None:
            conditions.append("m.own_rating >= ?")
            params.append(filters.min_rating)
        if filters.actor_id is not None:
            conditions.append(
                "EXISTS (SELECT 1 FROM movie_cast mc "
                "WHERE mc.movie_id = m.id AND mc.person_id = ?)"
            )
            params.append(filters.actor_id)
        # favorites_only намеренно не учитывается: его обрабатывает UI
        # (Разработчик 2), объединяя результат с user.db.
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        return where, params

    def _genres_by_movie(self, movie_ids: list[int]) -> dict[int, list[str]]:
        result: dict[int, list[str]] = {movie_id: [] for movie_id in movie_ids}
        if not movie_ids:
            return result
        placeholders = ", ".join("?" * len(movie_ids))
        rows = self._conn.execute(
            f"SELECT mg.movie_id, g.name FROM movie_genres mg "
            f"JOIN genres g ON g.id = mg.genre_id "
            f"WHERE mg.movie_id IN ({placeholders}) "
            f"ORDER BY g.name",
            movie_ids,
        ).fetchall()
        for row in rows:
            result[row["movie_id"]].append(row["name"])
        return result

    @staticmethod
    def _card_from_row(row: sqlite3.Row, genres: list[str]) -> MovieCard:
        return MovieCard(
            id=row["id"],
            title_ru=row["title_ru"],
            title_original=row["title_original"],
            year=row["year"],
            poster_path=row["poster_path"],
            kp_rating=row["kp_rating"],
            imdb_rating=row["imdb_rating"],
            own_rating=row["own_rating"],
            genres=list(genres),
        )

    def _cards_from_rows(self, rows: list[sqlite3.Row]) -> list[MovieCard]:
        genres = self._genres_by_movie([row["id"] for row in rows])
        return [
            self._card_from_row(row, genres.get(row["id"], []))
            for row in rows
        ]

    @staticmethod
    def _person_from_row(row: sqlite3.Row) -> Person:
        return Person(
            id=row["id"],
            name_ru=row["name_ru"],
            name_en=row["name_en"],
            imdb_id=row["imdb_id"],
            kinopoisk_id=row["kinopoisk_id"],
        )

    # ------------------------------------------------------------------
    # Публичный контракт
    # ------------------------------------------------------------------
    def get_movies(self, filters: MovieFilter | None = None) -> list[MovieCard]:
        filters = MovieFilter() if filters is None else filters
        self._validate_filters(filters)
        where, params = self._build_where(filters)
        order = _SORT_ORDER[filters.sort]
        offset = (filters.page - 1) * filters.limit
        rows = self._conn.execute(
            f"SELECT m.* FROM movies m{where} ORDER BY {order} LIMIT ? OFFSET ?",
            [*params, filters.limit, offset],
        ).fetchall()
        return self._cards_from_rows(rows)

    def count_movies(self, filters: MovieFilter | None = None) -> int:
        filters = MovieFilter() if filters is None else filters
        self._validate_filters(filters)
        where, params = self._build_where(filters)
        row = self._conn.execute(
            f"SELECT COUNT(*) AS count FROM movies m{where}", params
        ).fetchone()
        return int(row["count"])

    def get_movie(self, movie_id: int) -> MovieDetail | None:
        row = self._conn.execute(
            "SELECT * FROM movies WHERE id = ?", (movie_id,)
        ).fetchone()
        if row is None:
            return None
        genres = self._genres_by_movie([movie_id]).get(movie_id, [])
        cast_rows = self._conn.execute(
            "SELECT p.id, p.name_ru, p.name_en, p.imdb_id, p.kinopoisk_id, "
            "       mc.character_name, mc.ordering "
            "FROM movie_cast mc "
            "JOIN people p ON p.id = mc.person_id "
            "WHERE mc.movie_id = ? "
            "ORDER BY mc.ordering ASC, p.name_ru ASC",
            (movie_id,),
        ).fetchall()
        cast = [
            CastMember(
                person=self._person_from_row(cast_row),
                character_name=cast_row["character_name"],
                ordering=cast_row["ordering"],
            )
            for cast_row in cast_rows
        ]
        return MovieDetail(
            id=row["id"],
            title_ru=row["title_ru"],
            title_original=row["title_original"],
            year=row["year"],
            poster_path=row["poster_path"],
            kp_rating=row["kp_rating"],
            imdb_rating=row["imdb_rating"],
            own_rating=row["own_rating"],
            genres=genres,
            description=row["description"],
            trailer_youtube_id=row["trailer_youtube_id"],
            kinopoisk_id=row["kinopoisk_id"],
            imdb_id=row["imdb_id"],
            kp_votes=row["kp_votes"],
            imdb_votes=row["imdb_votes"],
            runtime_minutes=row["runtime_minutes"],
            slug=row["slug"],
            updated_at=row["updated_at"],
            cast=cast,
        )

    def get_genres(self) -> list[Genre]:
        rows = self._conn.execute(
            "SELECT id, name FROM genres ORDER BY name"
        ).fetchall()
        return [Genre(id=row["id"], name=row["name"]) for row in rows]

    def get_years_range(self) -> tuple[int, int]:
        row = self._conn.execute(
            "SELECT MIN(year) AS min_year, MAX(year) AS max_year "
            "FROM movies WHERE year IS NOT NULL"
        ).fetchone()
        min_year = row["min_year"]
        max_year = row["max_year"]
        return (int(min_year) if min_year is not None else 0,
                int(max_year) if max_year is not None else 0)

    def search_actors(self, query: str) -> list[Person]:
        text = normalize_text(query)
        if not text:
            return []
        pattern = f"%{escape_like(text)}%"
        rows = self._conn.execute(
            "SELECT id, name_ru, name_en, imdb_id, kinopoisk_id FROM people "
            "WHERE normalize(name_ru) LIKE ? ESCAPE '\\' "
            "   OR normalize(name_en) LIKE ? ESCAPE '\\' "
            "ORDER BY normalize(name_ru) ASC, id ASC",
            (pattern, pattern),
        ).fetchall()
        return [self._person_from_row(row) for row in rows]

    def get_actor(self, person_id: int) -> Person | None:
        row = self._conn.execute(
            "SELECT id, name_ru, name_en, imdb_id, kinopoisk_id "
            "FROM people WHERE id = ?",
            (person_id,),
        ).fetchone()
        return self._person_from_row(row) if row is not None else None

    def get_actor_films(self, person_id: int) -> list[MovieCard]:
        rows = self._conn.execute(
            "SELECT m.* FROM movies m "
            "JOIN movie_cast mc ON mc.movie_id = m.id "
            "WHERE mc.person_id = ? "
            "ORDER BY m.year IS NULL, m.year DESC, normalize(m.title_ru) ASC, m.id ASC",
            (person_id,),
        ).fetchall()
        return self._cards_from_rows(rows)
