"""Тесты вспомогательных функций сборки БД."""
from __future__ import annotations

from app.models.database import create_database
from scripts.build_db import (
    clean_characters,
    enrich_cast,
    poster_filename,
    upsert_person,
)


def test_clean_characters():
    assert clean_characters('["Andy Dufresne"]') == "Andy Dufresne"
    assert clean_characters('["Role 1", "Role 2"]') == "Role 1, Role 2"
    assert clean_characters("\\N") is None
    assert clean_characters(None) is None
    assert clean_characters("[]") is None


def test_enrich_cast_sets_role_and_imdb_id():
    kp_cast = [
        {
            "kinopoisk_id": 7987,
            "name_ru": "Тим Роббинс",
            "name_en": "Tim Robbins",
            "character_name": None,
            "ordering": 1,
        }
    ]
    imdb_cast = {
        "tt0111161": [
            {
                "nconst": "nm0000209",
                "name": "Tim Robbins",
                "characters": "Andy Dufresne",
                "ordering": 1,
            }
        ]
    }
    result = enrich_cast(kp_cast, "tt0111161", imdb_cast)
    assert result[0]["character_name"] == "Andy Dufresne"
    assert result[0]["imdb_id"] == "nm0000209"
    # Исходный список не мутируется.
    assert kp_cast[0]["character_name"] is None


def test_enrich_cast_fallback_to_imdb_when_kp_empty():
    imdb_cast = {
        "tt0111161": [
            {
                "nconst": "nm0000209",
                "name": "Tim Robbins",
                "characters": "Andy",
                "ordering": 1,
            }
        ]
    }
    result = enrich_cast([], "tt0111161", imdb_cast)
    assert len(result) == 1
    assert result[0]["name_ru"] == "Tim Robbins"
    assert result[0]["imdb_id"] == "nm0000209"
    assert result[0]["kinopoisk_id"] is None


def test_upsert_person_deduplicates(tmp_path):
    conn = create_database(tmp_path / "people.db")
    first = upsert_person(conn, "Тим Роббинс", "Tim Robbins", 7987, "nm0000209")
    second = upsert_person(conn, "Тим Роббинс", "Tim Robbins", 7987, "nm0000209")
    assert first == second
    assert conn.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 1
    # Тот же IMDb-ID с другим kinopoisk_id переиспользует существующую запись.
    third = upsert_person(conn, "Другой актёр", "Other Actor", 9999, "nm0000209")
    assert third == first
    assert conn.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 1
    conn.close()


def test_poster_filename():
    film = {"kinopoisk_id": 326}
    assert poster_filename(film, "tt0111161") == "tt0111161.jpg"
    assert poster_filename(film, None) == "kp_326.jpg"
