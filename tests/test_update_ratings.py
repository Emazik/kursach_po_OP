"""Тесты обновления рейтингов без создания дублей."""
from __future__ import annotations

import pytest

from app.models.database import create_database
from app.services.rating_service import RatingService
from scripts.update_ratings import apply_rating_updates, integrity_counts


@pytest.fixture()
def conn(tmp_path):
    connection = create_database(tmp_path / "ratings.db")
    connection.execute(
        "INSERT INTO movies (id, title_ru, year, kp_rating, kp_votes, "
        "imdb_rating, imdb_votes, own_rating) VALUES (1, 'Фильм', 2000, "
        "8.0, 100, 7.0, 200, 7.5)"
    )
    connection.commit()
    yield connection
    connection.close()


def test_update_existing_row_without_duplicate(conn):
    before = integrity_counts(conn)
    counts = apply_rating_updates(
        conn,
        kp_updates={1: {"kp_rating": 8.5, "kp_votes": 150}},
        imdb_updates={1: {"imdb_rating": 7.5, "imdb_votes": 250}},
    )
    assert counts == {"updated": 1, "skipped": 0}
    after = integrity_counts(conn)
    assert after == before == {
        "movies": 1,
        "duplicate_kinopoisk_ids": 0,
        "duplicate_imdb_ids": 0,
    }
    row = conn.execute(
        "SELECT kp_rating, kp_votes, imdb_rating, imdb_votes, own_rating "
        "FROM movies WHERE id = 1"
    ).fetchone()
    assert row["kp_rating"] == pytest.approx(8.5)
    assert row["kp_votes"] == 150
    assert row["imdb_rating"] == pytest.approx(7.5)
    assert row["imdb_votes"] == 250
    expected = RatingService.compute_own_rating(8.5, 150, 7.5, 250)
    assert row["own_rating"] == pytest.approx(expected)


def test_repeated_update_is_skipped(conn):
    updates = {
        "kp_updates": {1: {"kp_rating": 8.5, "kp_votes": 150}},
        "imdb_updates": {1: {"imdb_rating": 7.5, "imdb_votes": 250}},
    }
    assert apply_rating_updates(conn, **updates)["updated"] == 1
    assert apply_rating_updates(conn, **updates) == {"updated": 0, "skipped": 1}
    assert integrity_counts(conn)["movies"] == 1


def test_dry_run_does_not_change_database(conn):
    counts = apply_rating_updates(
        conn,
        kp_updates={1: {"kp_rating": 9.0, "kp_votes": 999}},
        dry_run=True,
    )
    assert counts == {"updated": 1, "skipped": 0}
    row = conn.execute(
        "SELECT kp_rating, kp_votes FROM movies WHERE id = 1"
    ).fetchone()
    assert row["kp_rating"] == pytest.approx(8.0)
    assert row["kp_votes"] == 100
