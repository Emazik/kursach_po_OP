"""Подключение к SQLite и инициализация схемы ``movies.db``.

Схема — контракт между Разработчиком 1 (владелец) и Разработчиком 2.
Описание полей и индексов см. в ``docs/CONTRACTS.md``.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.paths import get_movies_db_path
from app.services.search_service import normalize_text

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS movies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_ru TEXT NOT NULL,
    title_original TEXT,
    year INTEGER,
    description TEXT,
    poster_path TEXT,
    trailer_youtube_id TEXT,
    kinopoisk_id INTEGER UNIQUE,
    imdb_id TEXT UNIQUE,
    kp_rating REAL CHECK (kp_rating IS NULL OR (kp_rating >= 0 AND kp_rating <= 10)),
    kp_votes INTEGER CHECK (kp_votes IS NULL OR kp_votes >= 0),
    imdb_rating REAL CHECK (imdb_rating IS NULL OR (imdb_rating >= 0 AND imdb_rating <= 10)),
    imdb_votes INTEGER CHECK (imdb_votes IS NULL OR imdb_votes >= 0),
    own_rating REAL CHECK (own_rating IS NULL OR (own_rating >= 0 AND own_rating <= 10)),
    runtime_minutes INTEGER,
    slug TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS genres (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS movie_genres (
    movie_id INTEGER NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    genre_id INTEGER NOT NULL REFERENCES genres(id) ON DELETE CASCADE,
    PRIMARY KEY (movie_id, genre_id)
);

CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name_ru TEXT NOT NULL,
    name_en TEXT,
    imdb_id TEXT UNIQUE,
    kinopoisk_id INTEGER UNIQUE
);

CREATE TABLE IF NOT EXISTS movie_cast (
    movie_id INTEGER NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    character_name TEXT,
    ordering INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (movie_id, person_id)
);

CREATE TABLE IF NOT EXISTS import_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_movies_year ON movies(year);
CREATE INDEX IF NOT EXISTS idx_movies_kp_rating ON movies(kp_rating);
CREATE INDEX IF NOT EXISTS idx_movies_imdb_rating ON movies(imdb_rating);
CREATE INDEX IF NOT EXISTS idx_movies_own_rating ON movies(own_rating);
CREATE INDEX IF NOT EXISTS idx_movie_genres_genre ON movie_genres(genre_id);
CREATE INDEX IF NOT EXISTS idx_movie_cast_person ON movie_cast(person_id);
CREATE INDEX IF NOT EXISTS idx_people_name_ru ON people(name_ru);
CREATE INDEX IF NOT EXISTS idx_people_name_en ON people(name_en);
"""


def _sqlite_normalize(value: str | None) -> str:
    return normalize_text(value)


def get_connection(db_path: str | Path) -> sqlite3.Connection:
    """Открыть соединение SQLite с row_factory и внешними ключами."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("normalize", 1, _sqlite_normalize, deterministic=True)
    return conn


def initialize_database(conn: sqlite3.Connection) -> None:
    """Создать таблицы и индексы, если их ещё нет."""
    conn.executescript(SCHEMA_SQL)
    conn.commit()


def create_database(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Создать (или открыть существующую) ``movies.db`` с готовой схемой."""
    path = Path(db_path) if db_path is not None else get_movies_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = get_connection(path)
    initialize_database(conn)
    return conn
