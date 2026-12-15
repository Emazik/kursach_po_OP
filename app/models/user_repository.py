"""Пользовательская БД (избранное и оценки) — владелец Разработчик 2.

Контракт методов описан в ``docs/CONTRACTS.md``:
``UserRepository.is_favorite/add_favorite/remove_favorite/get_favorite_ids/
get_rating/set_rating/clear_rating``.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.paths import get_user_db_path


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _validate_movie_id(movie_id: int) -> int:
    if not isinstance(movie_id, int) or isinstance(movie_id, bool) or movie_id <= 0:
        raise ValueError("movie_id должен быть положительным целым числом")
    return movie_id


class UserRepository:
    """Хранение избранного и пользовательских оценок в ``user.db``."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_user_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS favorites (
                movie_id INTEGER PRIMARY KEY,
                added_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_ratings (
                movie_id INTEGER PRIMARY KEY,
                score INTEGER NOT NULL CHECK (score BETWEEN 1 AND 10),
                updated_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "UserRepository":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Публичный контракт
    # ------------------------------------------------------------------
    def is_favorite(self, movie_id: int) -> bool:
        _validate_movie_id(movie_id)
        row = self._conn.execute(
            "SELECT 1 FROM favorites WHERE movie_id = ?", (movie_id,)
        ).fetchone()
        return row is not None

    def add_favorite(self, movie_id: int) -> None:
        _validate_movie_id(movie_id)
        self._conn.execute(
            "INSERT INTO favorites (movie_id, added_at) VALUES (?, ?) "
            "ON CONFLICT(movie_id) DO UPDATE SET added_at = excluded.added_at",
            (movie_id, _now_iso()),
        )
        self._conn.commit()

    def remove_favorite(self, movie_id: int) -> None:
        _validate_movie_id(movie_id)
        self._conn.execute("DELETE FROM favorites WHERE movie_id = ?", (movie_id,))
        self._conn.commit()

    def get_favorite_ids(self) -> set[int]:
        rows = self._conn.execute("SELECT movie_id FROM favorites").fetchall()
        return {int(row["movie_id"]) for row in rows}

    def get_rating(self, movie_id: int) -> int | None:
        _validate_movie_id(movie_id)
        row = self._conn.execute(
            "SELECT score FROM user_ratings WHERE movie_id = ?", (movie_id,)
        ).fetchone()
        return int(row["score"]) if row is not None else None

    def set_rating(self, movie_id: int, score: int) -> None:
        _validate_movie_id(movie_id)
        if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 10:
            raise ValueError("score должен быть целым числом от 1 до 10")
        self._conn.execute(
            "INSERT INTO user_ratings (movie_id, score, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(movie_id) DO UPDATE SET "
            "score = excluded.score, updated_at = excluded.updated_at",
            (movie_id, score, _now_iso()),
        )
        self._conn.commit()

    def clear_rating(self, movie_id: int) -> None:
        _validate_movie_id(movie_id)
        self._conn.execute("DELETE FROM user_ratings WHERE movie_id = ?", (movie_id,))
        self._conn.commit()
