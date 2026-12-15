#!/usr/bin/env python3
"""Обновление рейтингов в ``data/movies.db`` без создания дублей.

Рейтинги Кинопоиска берутся со страниц фильмов, IMDb — из официального
датасета ``title.ratings.tsv.gz`` (скачивается в ``data/raw/imdb/updates``).
Обновляются только существующие строки ``movies`` (UPDATE по ``id``).

Запуск:
    python scripts/update_ratings.py --source both
    python scripts/update_ratings.py --source imdb
    python scripts/update_ratings.py --source kp --limit 10
"""
from __future__ import annotations

import argparse
import gzip
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.models.database import get_connection  # noqa: E402
from app.services.rating_service import RatingService  # noqa: E402
from kinopoisk_common import (  # noqa: E402
    DATA_DIR,
    KP_BASE_URL,
    RAW_DIR,
    KinopoiskClient,
    ensure_dir,
    polite_sleep,
)
from parse_kinopoisk import parse_film_page  # noqa: E402

IMDB_RATINGS_URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"
IMDB_UPDATE_DIR = RAW_DIR / "imdb" / "updates"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def download_imdb_ratings(path: Path, *, refresh: bool = False) -> Path:
    ensure_dir(path.parent)
    if path.exists() and path.stat().st_size > 1_000_000 and not refresh:
        return path
    part = path.with_name(path.name + ".part")
    print(f"Скачивание {IMDB_RATINGS_URL} ...", flush=True)
    with requests.get(
        IMDB_RATINGS_URL,
        stream=True,
        timeout=120,
        headers={"User-Agent": "Mozilla/5.0"},
    ) as response:
        response.raise_for_status()
        with part.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1 << 20):
                if chunk:
                    handle.write(chunk)
    part.replace(path)
    return path


def read_imdb_ratings(
    path: Path, imdb_ids: set[str]
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        for line in handle:
            fields = line.rstrip("\n").split("\t")
            if len(fields) != len(header):
                continue
            row = dict(zip(header, fields))
            tconst = row.get("tconst")
            if tconst not in imdb_ids:
                continue
            try:
                result[tconst] = {
                    "imdb_rating": float(row["averageRating"]),
                    "imdb_votes": int(row["numVotes"]),
                }
            except (KeyError, ValueError):
                continue
    return result


def fetch_kp_updates(
    rows: list[sqlite3.Row], *, delay: float = 1.5
) -> dict[int, dict[str, Any]]:
    """Получить свежие рейтинги Кинопоиска для строк movies."""
    updates: dict[int, dict[str, Any]] = {}
    client = KinopoiskClient()
    total = len(rows)
    for index, row in enumerate(rows, start=1):
        kp_id = row["kinopoisk_id"]
        if kp_id is None:
            continue
        try:
            html = client.get(f"{KP_BASE_URL}/film/{kp_id}/")
            parsed = parse_film_page(html, int(kp_id))
            updates[int(row["id"])] = {
                "kp_rating": parsed.get("kp_rating"),
                "kp_votes": parsed.get("kp_votes"),
            }
            print(
                f"[{index}/{total}] {row['title_ru']}: "
                f"KP {parsed.get('kp_rating')} ({parsed.get('kp_votes')})",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001
            print(
                f"[{index}/{total}] {row['title_ru']}: ОШИБКА {exc}",
                file=sys.stderr,
            )
        if index < total:
            polite_sleep(min(0.5, delay), max(0.6, delay))
    return updates


def apply_rating_updates(
    conn: sqlite3.Connection,
    *,
    kp_updates: dict[int, dict[str, Any]] | None = None,
    imdb_updates: dict[int, dict[str, Any]] | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Применить обновления рейтингов; возвращает счётчики изменений."""
    kp_updates = kp_updates or {}
    imdb_updates = imdb_updates or {}
    rows = conn.execute(
        "SELECT id, kp_rating, kp_votes, imdb_rating, imdb_votes FROM movies"
    ).fetchall()
    updated = 0
    skipped = 0
    now = _now()
    for row in rows:
        movie_id = int(row["id"])
        kp_rating = row["kp_rating"]
        kp_votes = row["kp_votes"]
        imdb_rating = row["imdb_rating"]
        imdb_votes = row["imdb_votes"]
        kp_update = kp_updates.get(movie_id)
        imdb_update = imdb_updates.get(movie_id)
        changed = False
        if kp_update and kp_update.get("kp_rating") is not None:
            new_rating = kp_update["kp_rating"]
            new_votes = kp_update.get("kp_votes")
            if new_rating != kp_rating or new_votes != kp_votes:
                kp_rating, kp_votes = new_rating, new_votes
                changed = True
        if imdb_update and imdb_update.get("imdb_rating") is not None:
            new_rating = imdb_update["imdb_rating"]
            new_votes = imdb_update.get("imdb_votes")
            if new_rating != imdb_rating or new_votes != imdb_votes:
                imdb_rating, imdb_votes = new_rating, new_votes
                changed = True
        if not changed:
            skipped += 1
            continue
        own_rating = RatingService.compute_own_rating(
            kp_rating, kp_votes, imdb_rating, imdb_votes
        )
        if not dry_run:
            conn.execute(
                "UPDATE movies SET kp_rating = ?, kp_votes = ?, "
                "imdb_rating = ?, imdb_votes = ?, own_rating = ?, "
                "updated_at = ? WHERE id = ?",
                (
                    kp_rating,
                    kp_votes,
                    imdb_rating,
                    imdb_votes,
                    own_rating,
                    now,
                    movie_id,
                ),
            )
        updated += 1
    if not dry_run:
        conn.commit()
    return {"updated": updated, "skipped": skipped}


def integrity_counts(conn: sqlite3.Connection) -> dict[str, int]:
    total = conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
    duplicates_kp = conn.execute(
        "SELECT COUNT(*) FROM (SELECT kinopoisk_id FROM movies "
        "WHERE kinopoisk_id IS NOT NULL GROUP BY kinopoisk_id "
        "HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    duplicates_imdb = conn.execute(
        "SELECT COUNT(*) FROM (SELECT imdb_id FROM movies "
        "WHERE imdb_id IS NOT NULL GROUP BY imdb_id HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    return {
        "movies": int(total),
        "duplicate_kinopoisk_ids": int(duplicates_kp),
        "duplicate_imdb_ids": int(duplicates_imdb),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DATA_DIR / "movies.db")
    parser.add_argument(
        "--source",
        choices=("both", "kp", "imdb"),
        default="both",
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--delay", type=float, default=1.5)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--refresh-imdb", action="store_true", help="перекачать title.ratings"
    )
    args = parser.parse_args()

    if not args.db.exists():
        print(f"Нет базы {args.db}", file=sys.stderr)
        return 2
    conn = get_connection(args.db)
    before = integrity_counts(conn)
    print(f"До обновления: {before}", flush=True)

    default_row_factory = conn.row_factory
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, title_ru, kinopoisk_id, imdb_id FROM movies ORDER BY id"
    ).fetchall()
    if args.limit:
        rows = rows[: args.limit]

    kp_updates: dict[int, dict[str, Any]] = {}
    imdb_by_movie: dict[int, dict[str, Any]] = {}
    if args.source in ("both", "kp"):
        kp_updates = fetch_kp_updates(rows, delay=args.delay)
    if args.source in ("both", "imdb"):
        imdb_ids = {row["imdb_id"] for row in rows if row["imdb_id"]}
        imdb_values: dict[str, dict[str, Any]] = {}
        if imdb_ids:
            path = download_imdb_ratings(
                IMDB_UPDATE_DIR / "title.ratings.tsv.gz",
                refresh=args.refresh_imdb,
            )
            imdb_values = read_imdb_ratings(path, imdb_ids)
        for row in rows:
            if row["imdb_id"] and row["imdb_id"] in imdb_values:
                imdb_by_movie[int(row["id"])] = imdb_values[row["imdb_id"]]

    counts = apply_rating_updates(
        conn,
        kp_updates=kp_updates,
        imdb_updates=imdb_by_movie,
        dry_run=args.dry_run,
    )
    after = integrity_counts(conn)
    print(f"Обновление: {counts}", flush=True)
    print(f"После обновления: {after}", flush=True)
    conn.close()
    if args.dry_run:
        print("Режим --dry-run: база не изменена", flush=True)
    return 0 if after == before else 1


if __name__ == "__main__":
    raise SystemExit(main())
