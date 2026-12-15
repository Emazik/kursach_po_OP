#!/usr/bin/env python3
"""Парсинг страниц фильмов Кинопоиска (500 фильмов из top500).

Для каждого фильма сохраняются:
* ``data/raw/kinopoisk/films/<kp_id>.json`` — разобранные данные;
* ``data/raw/kinopoisk/html/<kp_id>.html.gz`` — сырая страница (кэш).

Данные: название, год, описание, постер, рейтинги Кинопоиска и IMDb,
голоса, жанры, длительность, актёры, id трейлера Кинопоиска.

Запуск:
    python scripts/parse_kinopoisk.py
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kinopoisk_common import (  # noqa: E402
    KP_RAW_DIR,
    RAW_DIR,
    KinopoiskClient,
    ensure_dir,
    parse_ld_json,
    parse_ssr_apollo,
    polite_sleep,
    save_gzip_text,
    write_json,
)

ACTOR_BLOCK = 'members({"limit":10,"role":["ACTOR","CAMEO","UNCREDITED"]})'


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _normalize_year(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if not value:
        return None
    match = re.search(r"\d{4}", str(value))
    return int(match.group(0)) if match else None


def _movie_ld(html: str) -> dict[str, Any]:
    for data in parse_ld_json(html):
        if data.get("@type") == "Movie":
            return data
    return {}


def _people_from_cast(apollo: dict[str, Any], film: dict[str, Any]) -> list[dict]:
    block = film.get(ACTOR_BLOCK) or {}
    result: list[dict] = []
    seen: set[int] = set()
    for position, member in enumerate(block.get("items", []), start=1):
        ref = (member.get("person") or {}).get("__ref")
        person = apollo.get(ref or "", {})
        person_kp_id = _to_int(person.get("id"))
        if person_kp_id is None or person_kp_id in seen:
            continue
        seen.add(person_kp_id)
        result.append(
            {
                "kinopoisk_id": person_kp_id,
                "name_ru": person.get("name"),
                "name_en": person.get("originalName"),
                "character_name": member.get("characterName") or None,
                "ordering": position,
            }
        )
    return result


def _people_from_ld(ld: dict[str, Any]) -> list[dict]:
    result: list[dict] = []
    for position, person in enumerate(ld.get("actor") or [], start=1):
        url = str(person.get("url") or "")
        match = re.search(r"/name/(\d+)/", url)
        result.append(
            {
                "kinopoisk_id": int(match.group(1)) if match else None,
                "name_ru": person.get("name"),
                "name_en": None,
                "character_name": None,
                "ordering": position,
            }
        )
    return result


def parse_film_page(html: str, kinopoisk_id: int) -> dict[str, Any]:
    """Преобразовать HTML страницы фильма в словарь полей."""
    ld = _movie_ld(html)
    apollo = parse_ssr_apollo(html)
    film = apollo.get(f"Film:{kinopoisk_id}") or {}

    rating = film.get("rating") or {}
    kp_rating_block = rating.get("kinopoisk") or {}
    imdb_rating_block = rating.get("imdb") or {}
    aggregate = ld.get("aggregateRating") or {}

    kp_rating = _to_float(kp_rating_block.get("value"))
    kp_votes = _to_int(kp_rating_block.get("count"))
    if kp_rating is None:
        kp_rating = _to_float(aggregate.get("ratingValue"))
    if kp_votes is None:
        kp_votes = _to_int(aggregate.get("ratingCount"))
    imdb_rating = _to_float(imdb_rating_block.get("value"))
    imdb_votes = _to_int(imdb_rating_block.get("count"))

    title = film.get("title") or {}
    title_ru = title.get("russian") or ld.get("name")
    title_original = (
        title.get("original")
        or ld.get("alternateName")
        or ld.get("alternativeHeadline")
    )
    year = _normalize_year(film.get("productionYear") or ld.get("datePublished"))
    duration = _to_int(film.get("duration"))
    if duration is None:
        duration = _to_int(ld.get("timeRequired"))
    description = ld.get("description") or film.get("synopsis") or film.get(
        "shortDescription"
    )
    poster_url = ld.get("image")
    if not poster_url:
        covers = ((film.get("gallery") or {}).get("covers") or {})
        poster_url = (covers.get("square") or {}).get("avatarsUrl")
        if poster_url and poster_url.startswith("//"):
            poster_url = "https:" + poster_url

    genres: list[str] = []
    for ref in film.get("genres") or []:
        genre = apollo.get((ref or {}).get("__ref") or "", {})
        name = genre.get("name")
        if name:
            genres.append(str(name)[:1].upper() + str(name)[1:])
    if not genres:
        genres = [str(g)[:1].upper() + str(g)[1:] for g in ld.get("genre") or []]
    genres = list(dict.fromkeys(genres))

    cast = _people_from_cast(apollo, film) or _people_from_ld(ld)
    trailer_ref = (film.get("mainTrailer") or {}).get("__ref")
    trailer = apollo.get(trailer_ref or "") or {}

    return {
        "kinopoisk_id": kinopoisk_id,
        "title_ru": title_ru,
        "title_original": title_original,
        "year": year,
        "description": description,
        "poster_url": poster_url,
        "kp_rating": kp_rating,
        "kp_votes": kp_votes,
        "imdb_rating": imdb_rating,
        "imdb_votes": imdb_votes,
        "runtime_minutes": duration,
        "genres": genres,
        "cast": cast,
        "trailer_kinopoisk_id": _to_int(trailer.get("id")),
        "parsed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def load_top500(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload["items"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--delay", type=float, default=1.5)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--no-html-cache", action="store_true")
    args = parser.parse_args()

    top500_path = RAW_DIR / "top500.json"
    if not top500_path.exists():
        print(
            "Нет data/raw/top500.json — сначала запустите "
            "python scripts/collect_top500.py",
            file=sys.stderr,
        )
        return 2
    items = load_top500(top500_path)
    if args.limit:
        items = items[: args.limit]
    items = [item for item in items if item["position"] >= args.start]

    films_dir = ensure_dir(KP_RAW_DIR / "films")
    html_dir = ensure_dir(KP_RAW_DIR / "html")
    client = KinopoiskClient()
    failures: list[dict] = []
    total = len(items)
    for index, item in enumerate(items, start=1):
        kp_id = int(item["kinopoisk_id"])
        out_path = films_dir / f"{kp_id}.json"
        if out_path.exists() and not args.force:
            print(f"[{index}/{total}] {kp_id}: уже есть, пропуск", flush=True)
            continue
        url = item.get("url") or f"https://www.kinopoisk.ru/film/{kp_id}/"
        try:
            html = client.get(url)
            if not args.no_html_cache:
                save_gzip_text(html_dir / f"{kp_id}.html.gz", html)
            data = parse_film_page(html, kp_id)
            data["source_url"] = url
            write_json(out_path, data)
            print(
                f"[{index}/{total}] {kp_id}: {data.get('title_ru')} "
                f"({data.get('year')}), жанров {len(data.get('genres') or [])}, "
                f"актёров {len(data.get('cast') or [])}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001 - продолжаем сбор
            failures.append({"kinopoisk_id": kp_id, "error": str(exc)})
            print(f"[{index}/{total}] {kp_id}: ОШИБКА {exc}", flush=True)
        if index < total:
            polite_sleep(min(0.5, args.delay), max(0.6, args.delay))

    summary = {
        "processed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "requested": total,
        "parsed_files": len(list(films_dir.glob("*.json"))),
        "failures": failures,
    }
    write_json(KP_RAW_DIR / "parse_summary.json", summary)
    print(
        f"Готово: обработано {total}, ошибок {len(failures)}, "
        f"файлов в кэше {summary['parsed_files']}",
        flush=True,
    )
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
