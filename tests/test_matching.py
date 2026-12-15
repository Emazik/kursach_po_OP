"""Тесты алгоритма сопоставления фильмов Кинопоиск ↔ IMDb."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.match_movies import (  # noqa: E402
    match_film_titles,
    normalize_match_title,
)


def make_candidate(tconst: str, title: str, year: int, original: str | None = None) -> dict:
    norms = {
        normalize_match_title(title),
        normalize_match_title(original),
    }
    norms.discard("")
    return {
        "tconst": tconst,
        "primary_title": title,
        "original_title": original or "",
        "year": year,
        "norms": tuple(sorted(norms)),
    }


def make_index(candidates: list[dict]):
    by_year: dict[int, list[dict]] = {}
    by_title: dict[str, list[dict]] = {}
    for candidate in candidates:
        by_year.setdefault(candidate["year"], []).append(candidate)
        for norm in candidate["norms"]:
            by_title.setdefault(norm, []).append(candidate)
    return by_year, by_title


def test_normalize_title():
    assert normalize_match_title("  Ёлки: The Movie!  ") == "елки the movie"
    assert normalize_match_title("The Matrix") == "the matrix"
    assert normalize_match_title("Легенда №17") == normalize_match_title("Легенда No. 17")
    assert normalize_match_title("") == ""
    assert normalize_match_title(None) == ""


def test_exact_title_and_year():
    candidates = [
        make_candidate("tt0133093", "The Matrix", 1999),
        make_candidate("tt10838180", "The Matrix Resurrections", 2021),
    ]
    by_year, by_title = make_index(candidates)
    result = match_film_titles(["The Matrix"], 1999, by_year, by_title)
    assert result["confidence"] == "high"
    assert result["candidate"]["tconst"] == "tt0133093"
    assert result["method"] == "exact"
    assert result["score"] == 100.0


def test_exact_match_via_aka_title():
    candidates = [make_candidate("tt0079944", "Stalker", 1979)]
    by_year, by_title = make_index(candidates)
    by_aka = {"сталкер": candidates}
    result = match_film_titles(
        ["Сталкер"], 1979, by_year, by_title, by_aka=by_aka
    )
    assert result["confidence"] == "high"
    assert result["candidate"]["tconst"] == "tt0079944"


def test_exact_title_year_tolerance():
    candidates = [make_candidate("tt0111161", "The Shawshank Redemption", 1994)]
    by_year, by_title = make_index(candidates)
    result = match_film_titles(
        ["The Shawshank Redemption"], 1995, by_year, by_title, year_tolerance=1
    )
    assert result["confidence"] == "high"
    assert result["year_diff"] == 1


def test_year_outside_tolerance_rejected():
    candidates = [make_candidate("tt0111161", "The Shawshank Redemption", 1994)]
    by_year, by_title = make_index(candidates)
    result = match_film_titles(
        ["The Shawshank Redemption"], 1996, by_year, by_title, year_tolerance=1
    )
    assert result["confidence"] == "none"
    assert result["candidate"] is None


def test_fuzzy_match_with_subtitle_difference():
    candidates = [
        make_candidate(
            "tt0120737",
            "The Lord of the Rings: The Fellowship of the Ring",
            2001,
        )
    ]
    by_year, by_title = make_index(candidates)
    result = match_film_titles(
        ["The Lord of the Rings The Fellowship of the Ring"], 2001, by_year, by_title
    )
    assert result["confidence"] == "high"
    assert result["candidate"]["tconst"] == "tt0120737"
    assert result["method"] in {"exact", "fuzzy"}


def test_russian_title_matches_imdb_original():
    candidates = [
        make_candidate(
            "tt0111161",
            "The Shawshank Redemption",
            1994,
            original="Побег из Шоушенка",
        )
    ]
    by_year, by_title = make_index(candidates)
    result = match_film_titles(["Побег из Шоушенка"], 1994, by_year, by_title)
    assert result["confidence"] == "high"
    assert result["candidate"]["tconst"] == "tt0111161"


def test_ambiguous_same_title_and_year():
    candidates = [
        make_candidate("tt0000001", "Дубликат", 2020),
        make_candidate("tt0000002", "Дубликат", 2020),
    ]
    by_year, by_title = make_index(candidates)
    result = match_film_titles(["Дубликат"], 2020, by_year, by_title)
    assert result["confidence"] == "ambiguous"
    assert len(result["candidates"]) == 2


def test_no_similar_title_returns_none():
    candidates = [make_candidate("tt0000003", "Совсем другое кино", 2000)]
    by_year, by_title = make_index(candidates)
    result = match_film_titles(["Матрица"], 2000, by_year, by_title)
    assert result["confidence"] == "none"
    assert result["candidate"] is None


def test_missing_title_or_year_returns_none():
    by_year, by_title = make_index(
        [make_candidate("tt0000004", "Фильм", 2000)]
    )
    assert match_film_titles([None, ""], 2000, by_year, by_title)["confidence"] == "none"
    assert match_film_titles(["Фильм"], None, by_year, by_title)["confidence"] == "none"


def test_prefers_exact_year_over_neighbor_year():
    candidates = [
        make_candidate("tt0000005", "Ремейк", 2001),
        make_candidate("tt0000006", "Ремейк", 2000),
    ]
    by_year, by_title = make_index(candidates)
    result = match_film_titles(["Ремейк"], 2000, by_year, by_title)
    assert result["confidence"] == "high"
    assert result["candidate"]["tconst"] == "tt0000006"
    assert result["year_diff"] == 0
