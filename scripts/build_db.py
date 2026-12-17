#!/usr/bin/env python3
"""Сборка базы данных ``data/movies.db``.

Источники:
* ``data/raw/top500.json`` и ``data/raw/kinopoisk/films/*.json`` — данные Кинопоиска;
* ``data/raw/matched.json`` — уверенные совпадения с IMDb (из match_movies.py);
* ``data/raw/trailers.json`` — кэш YouTube-ID трейлеров.

Скрипт также скачивает и сжимает постеры в ``data/posters/`` и (при
необходимости) ищет трейлеры на YouTube через yt-dlp.

Запуск:
    python scripts/build_db.py
    python scripts/build_db.py --trailers-only
    python scripts/build_db.py --skip-trailers --skip-posters
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sqlite3
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.models.database import create_database  # noqa: E402
from app.services.rating_service import RatingService  # noqa: E402
from kinopoisk_common import (  # noqa: E402
    DATA_DIR,
    KP_RAW_DIR,
    RAW_DIR,
    ensure_dir,
    write_json,
)
from match_movies import normalize_match_title  # noqa: E402

FILMS_DIR = KP_RAW_DIR / "films"
POSTERS_DIR = DATA_DIR / "posters"
TRAILERS_PATH = RAW_DIR / "trailers.json"
MATCHED_PATH = RAW_DIR / "matched.json"
POSTER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)
YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
TRAILER_WORDS = ("трейлер", "trailer", "тизер", "teaser")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_top500_positions(path: Path | None = None) -> dict[int, int]:
    path = path or (RAW_DIR / "top500.json")
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {
        int(item["kinopoisk_id"]): int(item.get("position", index))
        for index, item in enumerate(payload.get("items", []), start=1)
    }


def load_excluded_ids(path: Path | None = None) -> set[int]:
    """ID Кинопоиска, которые нужно исключить из базы (дубли и т.п.)."""
    path = path or (ROOT / "data" / "seed" / "excluded_movies.json")
    if not path.exists():
        return set()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return {int(item) for item in payload.get("kinopoisk_ids", [])}
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return set()


def load_films(films_dir: Path = FILMS_DIR) -> list[dict[str, Any]]:
    films: list[dict[str, Any]] = []
    for path in films_dir.glob("*.json"):
        try:
            films.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Пропущен файл {path}: {exc}", file=sys.stderr)
    positions = load_top500_positions()
    films.sort(
        key=lambda film: (
            positions.get(int(film.get("kinopoisk_id", 0)), 10**9),
            int(film.get("kinopoisk_id", 0)),
        )
    )
    excluded = load_excluded_ids()
    if excluded:
        films = [
            film for film in films
            if int(film.get("kinopoisk_id", 0)) not in excluded
        ]
    return films


def load_matches(path: Path = MATCHED_PATH) -> dict[int, dict[str, Any]]:
    if not path.exists():
        print(
            f"ВНИМАНИЕ: нет {path}; фильмы будут без imdb_id "
            "(IMDb-рейтинги возьмутся из данных Кинопоиска)",
            file=sys.stderr,
        )
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = payload.get("items", []) if isinstance(payload, dict) else payload
    return {
        int(item["kinopoisk_id"]): item
        for item in items
        if item.get("kinopoisk_id") is not None
    }


def load_trailer_cache(path: Path = TRAILERS_PATH) -> dict[int, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    items = payload.get("items", payload)
    if not isinstance(items, dict):
        return {}
    return {int(key): value for key, value in items.items() if value}


def clean_characters(raw: str | None) -> str | None:
    """Привести поле characters из IMDb (JSON-список) к строке."""
    if not raw or raw == "\\N":
        return None
    try:
        value = json.loads(raw)
        parts = value if isinstance(value, list) else [value]
    except (TypeError, json.JSONDecodeError):
        parts = [raw.strip("[]")]
    cleaned = [
        str(part).strip().strip("\"'")
        for part in parts
        if part is not None and str(part).strip()
    ]
    return ", ".join(cleaned) or None


def load_imdb_cast() -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
    """Загрузить отфильтрованные principals/names (после --cast)."""
    principals_path = RAW_DIR / "imdb" / "title.principals.matched.tsv"
    names_path = RAW_DIR / "imdb" / "name.basics.matched.tsv"
    if not principals_path.exists() or not names_path.exists():
        return {}, {}
    names: dict[str, str] = {}
    with names_path.open("r", encoding="utf-8", newline="") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        for line in handle:
            fields = line.rstrip("\n").split("\t")
            if len(fields) != len(header):
                continue
            row = dict(zip(header, fields))
            names[row["nconst"]] = row["primaryName"]
    cast_by_movie: dict[str, list[dict[str, Any]]] = {}
    with principals_path.open("r", encoding="utf-8", newline="") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        for line in handle:
            fields = line.rstrip("\n").split("\t")
            if len(fields) != len(header):
                continue
            row = dict(zip(header, fields))
            cast_by_movie.setdefault(row["tconst"], []).append(
                {
                    "nconst": row["nconst"],
                    "name": names.get(row["nconst"], ""),
                    "characters": clean_characters(row.get("characters")),
                    "ordering": int(row.get("ordering") or 0),
                }
            )
    return cast_by_movie, names


def enrich_cast(
    film_cast: list[dict[str, Any]] | None,
    imdb_id: str | None,
    cast_by_movie: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Дополнить актёров Кинопоиска ролями/IMDb-ID из IMDb principals."""
    cast = [dict(actor) for actor in (film_cast or [])]
    imdb_people = cast_by_movie.get(imdb_id or "", [])
    if not cast and imdb_people:
        return [
            {
                "kinopoisk_id": None,
                "name_ru": person.get("name") or person["nconst"],
                "name_en": person.get("name"),
                "character_name": person.get("characters"),
                "ordering": index,
                "imdb_id": person["nconst"],
            }
            for index, person in enumerate(imdb_people[:10], start=1)
        ]
    if not cast or not imdb_people:
        return cast
    by_name: dict[str, list[dict[str, Any]]] = {}
    for person in imdb_people:
        norm = normalize_match_title(person.get("name"))
        if norm:
            by_name.setdefault(norm, []).append(person)
    for actor in cast:
        names = {
            normalize_match_title(actor.get("name_en")),
            normalize_match_title(actor.get("name_ru")),
        } - {""}
        for norm in names:
            matches = by_name.get(norm, [])
            if len(matches) == 1:
                person = matches[0]
                if not actor.get("character_name"):
                    actor["character_name"] = person.get("characters")
                actor["imdb_id"] = person["nconst"]
                break
    return cast


def upsert_person(
    conn: sqlite3.Connection,
    name_ru: str,
    name_en: str | None,
    kinopoisk_id: int | None,
    imdb_id: str | None,
) -> int:
    if kinopoisk_id is not None:
        row = conn.execute(
            "SELECT id FROM people WHERE kinopoisk_id = ?", (kinopoisk_id,)
        ).fetchone()
        if row:
            person_id = int(row[0])
            if imdb_id:
                conn.execute(
                    "UPDATE OR IGNORE people SET imdb_id = ? WHERE id = ?",
                    (imdb_id, person_id),
                )
            return person_id
    if imdb_id:
        row = conn.execute(
            "SELECT id FROM people WHERE imdb_id = ?", (imdb_id,)
        ).fetchone()
        if row:
            return int(row[0])
    try:
        cursor = conn.execute(
            "INSERT INTO people (name_ru, name_en, imdb_id, kinopoisk_id) "
            "VALUES (?, ?, ?, ?)",
            (name_ru, name_en, imdb_id, kinopoisk_id),
        )
        return int(cursor.lastrowid)
    except sqlite3.IntegrityError:
        cursor = conn.execute(
            "INSERT INTO people (name_ru, name_en, imdb_id, kinopoisk_id) "
            "VALUES (?, ?, NULL, ?)",
            (name_ru, name_en, kinopoisk_id),
        )
        return int(cursor.lastrowid)


def save_trailer_cache(cache: dict[int, dict[str, Any]], path: Path = TRAILERS_PATH) -> None:
    write_json(
        path,
        {
            "updated_at": _now(),
            "count": len(cache),
            "items": {str(key): value for key, value in sorted(cache.items())},
        },
    )


def _youtube_video_renderers(data: Any) -> list[dict[str, Any]]:
    """Собрать объекты videoRenderer из ytInitialData (обход дерева)."""
    results: list[dict[str, Any]] = []
    stack: list[Any] = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if "videoRenderer" in node and isinstance(node["videoRenderer"], dict):
                results.append(node["videoRenderer"])
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return results


def _search_youtube_http(query: str) -> dict[str, Any] | None:
    """Быстрый поиск по HTML-выдаче YouTube без загрузки видео."""
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query)
    response = requests.get(
        url,
        timeout=30,
        headers={
            "User-Agent": POSTER_USER_AGENT,
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        },
    )
    response.raise_for_status()
    match = re.search(
        r"ytInitialData\s*=\s*(\{.*?\})\s*;\s*</script>",
        response.text,
        re.DOTALL,
    )
    if not match:
        return None
    data = json.loads(match.group(1))
    renderers = _youtube_video_renderers(data)
    best: dict[str, Any] | None = None
    for renderer in renderers:
        video_id = renderer.get("videoId") or ""
        if not YOUTUBE_ID_RE.match(video_id):
            continue
        title = ""
        title_obj = renderer.get("title") or {}
        runs = title_obj.get("runs") if isinstance(title_obj, dict) else None
        if runs:
            title = "".join(str(run.get("text", "")) for run in runs)
        item = {"id": video_id, "title": title}
        low = title.casefold()
        if any(word in low for word in TRAILER_WORDS):
            return item
        if best is None:
            best = item
    return best


def search_youtube_trailer(
    title_ru: str | None,
    title_original: str | None,
    year: int | None,
) -> dict[str, Any] | None:
    """Найти трейлер на YouTube через yt-dlp; вернуть YouTube-ID."""
    queries: list[str] = []
    if title_ru:
        queries.append(f"{title_ru} {year or ''} трейлер".strip())
    if title_original and title_original != title_ru:
        queries.append(f"{title_original} {year or ''} trailer".strip())

    for query in queries:
        try:
            entry = _search_youtube_http(query)
            if entry:
                return {
                    "youtube_id": entry["id"],
                    "video_title": entry.get("title"),
                    "query": query,
                    "source": "youtube-http",
                    "resolved_at": _now(),
                }
        except Exception as exc:  # noqa: BLE001 - YouTube нестабилен
            print(f"  YouTube HTTP-поиск не удался ({query!r}): {exc}", file=sys.stderr)
    # Запасной вариант — yt-dlp (медленнее, но лучше разбирает выдачу).
    try:
        from yt_dlp import YoutubeDL
    except ImportError:
        print("yt-dlp не установлен: pip install yt-dlp", file=sys.stderr)
        return None
    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 25,
        "retries": 1,
        "extract_flat": False,
    }
    for query in queries:
        try:
            with YoutubeDL(options) as ydl:
                info = ydl.extract_info(f"ytsearch1:{query}", download=False)
            entries = info.get("entries") or [info]
            if not entries:
                continue
            entry = entries[0]
            video_id = entry.get("id") or ""
            if YOUTUBE_ID_RE.match(video_id):
                return {
                    "youtube_id": video_id,
                    "video_title": entry.get("title"),
                    "query": query,
                    "source": "yt-dlp",
                    "resolved_at": _now(),
                }
        except Exception as exc:  # noqa: BLE001 - YouTube нестабилен
            print(f"  yt-dlp-поиск не удался ({query!r}): {exc}", file=sys.stderr)
    return None


def _trailer_task(film: dict[str, Any]):
    try:
        return (
            int(film["kinopoisk_id"]),
            search_youtube_trailer(
                film.get("title_ru"), film.get("title_original"), film.get("year")
            ),
            None,
        )
    except Exception as exc:  # noqa: BLE001
        return int(film["kinopoisk_id"]), None, str(exc)


def resolve_trailers(
    films: list[dict[str, Any]],
    *,
    cache_path: Path = TRAILERS_PATH,
    workers: int = 3,
    force: bool = False,
) -> dict[int, dict[str, Any]]:
    cache = load_trailer_cache(cache_path)
    if force:
        for film in films:
            cache.pop(int(film["kinopoisk_id"]), None)
    missing = [
        film
        for film in films
        if int(film["kinopoisk_id"]) not in cache
    ]
    total = len(missing)
    if not missing:
        print(f"Трейлеры: все {len(films)} уже в кэше", flush=True)
        return cache
    print(
        f"Трейлеры: ищем {total} из {len(films)} (потоков {workers})",
        flush=True,
    )
    done = 0
    success = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = [executor.submit(_trailer_task, film) for film in missing]
        for future in as_completed(futures):
            kp_id, result, error = future.result()
            done += 1
            if result:
                cache[kp_id] = result
                success += 1
            if error:
                print(f"  [{done}/{total}] {kp_id}: {error}", file=sys.stderr)
            if done % 10 == 0 or done == total:
                save_trailer_cache(cache, cache_path)
                print(
                    f"  [{done}/{total}] найдено {success}, "
                    f"в кэше {len(cache)}",
                    flush=True,
                )
    save_trailer_cache(cache, cache_path)
    print(
        f"Трейлеры: найдено {success} из {total}, всего в кэше {len(cache)}",
        flush=True,
    )
    return cache


def poster_filename(film: dict[str, Any], imdb_id: str | None = None) -> str:
    if imdb_id:
        return f"{imdb_id}.jpg"
    return f"kp_{int(film['kinopoisk_id'])}.jpg"


def download_poster(
    film: dict[str, Any],
    imdb_id: str | None,
    *,
    force: bool = False,
) -> tuple[str | None, str | None]:
    filename = poster_filename(film, imdb_id)
    dest = POSTERS_DIR / filename
    if dest.exists() and dest.stat().st_size > 500 and not force:
        return filename, None
    url = film.get("poster_url")
    if not url:
        return None, "нет poster_url"
    last_error: str | None = None
    for attempt in range(1, 3):
        try:
            response = requests.get(
                url,
                timeout=60,
                headers={
                    "User-Agent": POSTER_USER_AGENT,
                    "Referer": "https://www.kinopoisk.ru/",
                },
            )
            response.raise_for_status()
            image = Image.open(io.BytesIO(response.content)).convert("RGB")
            image = ImageOps.fit(
                image, (200, 300), method=Image.Resampling.LANCZOS
            )
            ensure_dir(POSTERS_DIR)
            tmp = dest.with_name(dest.name + ".tmp")
            image.save(tmp, "JPEG", quality=85, optimize=True)
            os.replace(tmp, dest)
            return filename, None
        except Exception as exc:  # noqa: BLE001 - пробуем ещё раз
            last_error = str(exc)
            if attempt == 1:
                time.sleep(1)
    return None, last_error


def download_all_posters(
    films: list[dict[str, Any]],
    matches: dict[int, dict[str, Any]],
    *,
    workers: int = 6,
    force: bool = False,
) -> dict[int, tuple[str | None, str | None]]:
    results: dict[int, tuple[str | None, str | None]] = {}
    task_map = {int(film["kinopoisk_id"]): film for film in films}

    def task(film: dict[str, Any]):
        kp_id = int(film["kinopoisk_id"])
        imdb_id = (matches.get(kp_id) or {}).get("imdb_id")
        filename, error = download_poster(film, imdb_id, force=force)
        return kp_id, filename, error

    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = [executor.submit(task, film) for film in films]
        done = 0
        for future in as_completed(futures):
            kp_id, filename, error = future.result()
            results[kp_id] = (filename, error)
            done += 1
            if error:
                print(f"  Постер {kp_id}: {error}", file=sys.stderr)
            if done % 50 == 0 or done == len(films):
                ok = sum(1 for name, _ in results.values() if name)
                print(f"  Постеры: {done}/{len(films)}, успешно {ok}", flush=True)
    return results


def _existing_posters(
    films: list[dict[str, Any]], matches: dict[int, dict[str, Any]]
) -> dict[int, tuple[str | None, str | None]]:
    results: dict[int, tuple[str | None, str | None]] = {}
    for film in films:
        kp_id = int(film["kinopoisk_id"])
        imdb_id = (matches.get(kp_id) or {}).get("imdb_id")
        filename = poster_filename(film, imdb_id)
        exists = (POSTERS_DIR / filename).exists()
        results[kp_id] = (filename if exists else None, None)
    return results


def _stat_count(conn, sql: str, params: tuple = ()) -> int:
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row else 0


def build_database(
    films: list[dict[str, Any]],
    matches: dict[int, dict[str, Any]],
    trailer_cache: dict[int, dict[str, Any]],
    poster_results: dict[int, tuple[str | None, str | None]],
    db_path: Path,
    imdb_cast: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    ensure_dir(db_path.parent)
    tmp_path = db_path.with_name(db_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    conn = create_database(tmp_path)
    now = _now()
    try:
        for film in films:
            kp_id = int(film["kinopoisk_id"])
            match = matches.get(kp_id) or {}
            imdb_id = match.get("imdb_id")
            imdb_rating = match.get("imdb_rating")
            imdb_votes = match.get("imdb_votes")
            if imdb_rating is None:
                imdb_rating = film.get("imdb_rating")
            if imdb_votes is None:
                imdb_votes = film.get("imdb_votes")
            kp_rating = film.get("kp_rating")
            kp_votes = film.get("kp_votes")
            own_rating = RatingService.compute_own_rating(
                kp_rating, kp_votes, imdb_rating, imdb_votes
            )
            poster_name = (poster_results.get(kp_id) or (None, None))[0]
            poster_path = f"posters/{poster_name}" if poster_name else None
            trailer = trailer_cache.get(kp_id) or {}
            trailer_youtube_id = trailer.get("youtube_id")
            title_ru = (
                film.get("title_ru")
                or film.get("title_original")
                or f"Фильм {kp_id}"
            )
            cursor = conn.execute(
                "INSERT INTO movies ("
                "title_ru, title_original, year, description, poster_path, "
                "trailer_youtube_id, kinopoisk_id, imdb_id, kp_rating, kp_votes, "
                "imdb_rating, imdb_votes, own_rating, runtime_minutes, slug, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    title_ru,
                    film.get("title_original"),
                    film.get("year"),
                    film.get("description"),
                    poster_path,
                    trailer_youtube_id,
                    kp_id,
                    imdb_id,
                    kp_rating,
                    kp_votes,
                    imdb_rating,
                    imdb_votes,
                    own_rating,
                    film.get("runtime_minutes"),
                    None,
                    now,
                ),
            )
            movie_id = cursor.lastrowid
            for genre in film.get("genres") or []:
                name = str(genre).strip()
                if not name:
                    continue
                conn.execute(
                    "INSERT OR IGNORE INTO genres (name) VALUES (?)", (name,)
                )
                genre_id = conn.execute(
                    "SELECT id FROM genres WHERE name = ?", (name,)
                ).fetchone()[0]
                conn.execute(
                    "INSERT OR IGNORE INTO movie_genres (movie_id, genre_id) "
                    "VALUES (?, ?)",
                    (movie_id, genre_id),
                )
            cast = enrich_cast(film.get("cast"), imdb_id, imdb_cast or {})
            for actor in cast:
                name_ru = actor.get("name_ru") or actor.get("name_en")
                if not name_ru:
                    continue
                person_kp_id = actor.get("kinopoisk_id")
                person_id = upsert_person(
                    conn,
                    name_ru,
                    actor.get("name_en"),
                    person_kp_id,
                    actor.get("imdb_id"),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO movie_cast "
                    "(movie_id, person_id, character_name, ordering) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        movie_id,
                        person_id,
                        actor.get("character_name"),
                        int(actor.get("ordering") or 0),
                    ),
                )
        top500_payload: dict[str, Any] = {}
        top500_path = RAW_DIR / "top500.json"
        if top500_path.exists():
            try:
                top500_payload = json.loads(top500_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                top500_payload = {}
        meta_rows = [
            (
                "schema_version",
                "1",
                now,
            ),
            (
                "built_at",
                now,
                now,
            ),
            (
                "source_top500",
                str(top500_payload.get("source") or "https://www.kinopoisk.ru/lists/movies/top500/"),
                now,
            ),
            (
                "top500_collected_at",
                str(top500_payload.get("collected_at") or ""),
                now,
            ),
            (
                "matched_imdb",
                str(len(matches)),
                now,
            ),
        ]
        conn.executemany(
            "INSERT INTO import_meta (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            meta_rows,
        )
        conn.commit()

        total = _stat_count(conn, "SELECT COUNT(*) FROM movies")
        stats = {
            "built_at": now,
            "db_path": str(db_path),
            "movies": total,
            "with_kp_rating": _stat_count(
                conn, "SELECT COUNT(*) FROM movies WHERE kp_rating IS NOT NULL"
            ),
            "with_imdb_rating": _stat_count(
                conn, "SELECT COUNT(*) FROM movies WHERE imdb_rating IS NOT NULL"
            ),
            "with_both_ratings": _stat_count(
                conn,
                "SELECT COUNT(*) FROM movies "
                "WHERE kp_rating IS NOT NULL AND imdb_rating IS NOT NULL",
            ),
            "with_own_rating": _stat_count(
                conn, "SELECT COUNT(*) FROM movies WHERE own_rating IS NOT NULL"
            ),
            "with_imdb_id": _stat_count(
                conn, "SELECT COUNT(*) FROM movies WHERE imdb_id IS NOT NULL"
            ),
            "with_description": _stat_count(
                conn,
                "SELECT COUNT(*) FROM movies "
                "WHERE description IS NOT NULL AND length(trim(description)) > 0",
            ),
            "with_poster": _stat_count(
                conn, "SELECT COUNT(*) FROM movies WHERE poster_path IS NOT NULL"
            ),
            "with_trailer": _stat_count(
                conn,
                "SELECT COUNT(*) FROM movies WHERE trailer_youtube_id IS NOT NULL",
            ),
            "with_genres": _stat_count(
                conn,
                "SELECT COUNT(*) FROM movies m WHERE EXISTS "
                "(SELECT 1 FROM movie_genres mg WHERE mg.movie_id = m.id)",
            ),
            "with_cast": _stat_count(
                conn,
                "SELECT COUNT(*) FROM movies m WHERE EXISTS "
                "(SELECT 1 FROM movie_cast mc WHERE mc.movie_id = m.id)",
            ),
            "genres": _stat_count(conn, "SELECT COUNT(*) FROM genres"),
            "people": _stat_count(conn, "SELECT COUNT(*) FROM people"),
            "movie_genres": _stat_count(conn, "SELECT COUNT(*) FROM movie_genres"),
            "movie_cast": _stat_count(conn, "SELECT COUNT(*) FROM movie_cast"),
            "duplicate_kinopoisk_ids": _stat_count(
                conn,
                "SELECT COUNT(*) FROM (SELECT kinopoisk_id FROM movies "
                "WHERE kinopoisk_id IS NOT NULL GROUP BY kinopoisk_id "
                "HAVING COUNT(*) > 1)",
            ),
            "duplicate_imdb_ids": _stat_count(
                conn,
                "SELECT COUNT(*) FROM (SELECT imdb_id FROM movies "
                "WHERE imdb_id IS NOT NULL GROUP BY imdb_id HAVING COUNT(*) > 1)",
            ),
        }
    finally:
        conn.close()
    os.replace(tmp_path, db_path)
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DATA_DIR / "movies.db")
    parser.add_argument("--skip-posters", action="store_true")
    parser.add_argument("--skip-trailers", action="store_true")
    parser.add_argument(
        "--trailers-only",
        action="store_true",
        help="только заполнить кэш трейлеров и выйти",
    )
    parser.add_argument("--force-posters", action="store_true")
    parser.add_argument("--force-trailers", action="store_true")
    parser.add_argument("--poster-workers", type=int, default=6)
    parser.add_argument("--trailer-workers", type=int, default=3)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    films = load_films()
    if not films:
        print("Нет разобранных фильмов", file=sys.stderr)
        return 2
    if args.limit:
        films = films[: args.limit]
    print(f"Фильмов для сборки: {len(films)}", flush=True)

    if args.trailers_only:
        resolve_trailers(
            films,
            workers=args.trailer_workers,
            force=args.force_trailers,
        )
        return 0

    matches = load_matches()
    if args.skip_trailers:
        trailer_cache = load_trailer_cache()
    else:
        trailer_cache = resolve_trailers(
            films,
            workers=args.trailer_workers,
            force=args.force_trailers,
        )
    if args.skip_posters:
        poster_results = _existing_posters(films, matches)
    else:
        poster_results = download_all_posters(
            films,
            matches,
            workers=args.poster_workers,
            force=args.force_posters,
        )
    imdb_cast, _ = load_imdb_cast()
    if imdb_cast:
        print(
            f"IMDb-состав: загружен для {len(imdb_cast)} фильмов",
            flush=True,
        )
    stats = build_database(
        films,
        matches,
        trailer_cache,
        poster_results,
        args.db,
        imdb_cast=imdb_cast,
    )
    stats_path = RAW_DIR / "build_stats.json"
    write_json(stats_path, stats)
    print("--- Статистика сборки ---", flush=True)
    for key, value in stats.items():
        print(f"{key}: {value}", flush=True)
    print(f"База сохранена: {args.db}", flush=True)
    print(f"Статистика: {stats_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
