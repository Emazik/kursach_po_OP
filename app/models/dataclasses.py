"""Датаклассы предметной области и фильтр каталога.

Это публичный контракт слоя данных (см. ``docs/CONTRACTS.md``).
"""
from __future__ import annotations

from dataclasses import dataclass, field

VALID_SORTS: tuple[str, ...] = (
    "own_rating_desc",
    "kp_rating_desc",
    "imdb_rating_desc",
    "title_asc",
    "title_desc",
    "year_desc",
    "year_asc",
)

DEFAULT_SORT = "own_rating_desc"


@dataclass(slots=True)
class MovieFilter:
    """Параметры поиска/фильтрации каталога.

    ``favorites_only`` обрабатывает UI (Разработчик 2) на уровне user.db;
    MovieRepository это поле не учитывает.
    """

    query: str = ""
    genre_id: int | None = None
    genre_ids: tuple[int, ...] = ()
    year_from: int | None = None
    year_to: int | None = None
    min_rating: float | None = None
    actor_id: int | None = None
    sort: str = DEFAULT_SORT
    page: int = 1
    limit: int = 50
    favorites_only: bool = False


@dataclass(frozen=True, slots=True)
class Genre:
    id: int
    name: str


@dataclass(frozen=True, slots=True)
class Person:
    id: int
    name_ru: str
    name_en: str | None = None
    imdb_id: str | None = None
    kinopoisk_id: int | None = None


@dataclass(slots=True)
class CastMember:
    person: Person
    character_name: str | None = None
    ordering: int = 0


@dataclass(slots=True)
class MovieCard:
    """Краткие данные фильма для списка/сетки."""

    id: int
    title_ru: str
    title_original: str | None = None
    year: int | None = None
    poster_path: str | None = None
    kp_rating: float | None = None
    imdb_rating: float | None = None
    own_rating: float | None = None
    genres: list[str] = field(default_factory=list)


@dataclass(slots=True)
class MovieDetail(MovieCard):
    """Полные данные фильма для карточки."""

    description: str | None = None
    trailer_youtube_id: str | None = None
    kinopoisk_id: int | None = None
    imdb_id: str | None = None
    kp_votes: int | None = None
    imdb_votes: int | None = None
    runtime_minutes: int | None = None
    slug: str | None = None
    updated_at: str | None = None
    cast: list[CastMember] = field(default_factory=list)
