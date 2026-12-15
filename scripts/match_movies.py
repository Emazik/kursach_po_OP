#!/usr/bin/env python3
"""Сопоставление фильмов Кинопоиска с IMDb datasets.

Алгоритм:
1. точное совпадение нормализованного названия (русского или оригинального)
   среди IMDb-фильмов с годом ±1;
2. для остальных — нечёткое сравнение (``rapidfuzz.fuzz.ratio``) с фильмами
   нужного года (и соседних лет);
3. спорные случаи (несколько близких кандидатов) сохраняются в
   ``data/raw/ambiguous_matches.json``.

Результат: ``data/raw/matched.json`` (только уверенные совпадения) и
``data/raw/ambiguous_matches.json``.

Запуск:
    python scripts/match_movies.py
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from rapidfuzz import fuzz

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kinopoisk_common import DATA_DIR, RAW_DIR, write_json  # noqa: E402

IMDB_DIR = RAW_DIR / "imdb"
FILMS_DIR = RAW_DIR / "kinopoisk" / "films"
DEFAULT_THRESHOLD = 90.0
DEFAULT_YEAR_TOLERANCE = 2
AMBIGUOUS_MIN_SCORE = 80.0
MARGIN = 5.0
YEAR_PENALTY = 8.0


def normalize_match_title(title: str | None) -> str:
    """Нормализовать название для сравнения (регистр, ё→е, пунктуация)."""
    if not title:
        return ""
    text = str(title).replace("№", " no ")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("ё", "е").replace("Ё", "Е").casefold()
    text = text.replace("_", " ")
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def _read_tsv(path: Path) -> Iterable[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        for line in handle:
            fields = line.rstrip("\n").split("\t")
            if len(fields) == len(header):
                yield dict(zip(header, fields))


def load_imdb_movies(
    basics_path: Path,
) -> tuple[dict[int, list[dict]], dict[str, list[dict]], dict[str, dict]]:
    """Прочитать compact-TSV IMDb и построить индексы по году и названию."""
    by_year: dict[int, list[dict]] = defaultdict(list)
    by_title: dict[str, list[dict]] = defaultdict(list)
    by_tconst: dict[str, dict] = {}
    for row in _read_tsv(basics_path):
        year_raw = row.get("startYear", "")
        if not year_raw.isdigit():
            continue
        year = int(year_raw)
        candidate = {
            "tconst": row["tconst"],
            "primary_title": row.get("primaryTitle") or "",
            "original_title": row.get("originalTitle") or "",
            "year": year,
        }
        norms = {
            normalize_match_title(candidate["primary_title"]),
            normalize_match_title(candidate["original_title"]),
        }
        norms.discard("")
        candidate["norms"] = tuple(sorted(norms))
        by_year[year].append(candidate)
        by_tconst[candidate["tconst"]] = candidate
        for norm in norms:
            by_title[norm].append(candidate)
    return by_year, by_title, by_tconst


def load_imdb_ratings(path: Path) -> dict[str, dict[str, Any]]:
    ratings: dict[str, dict[str, Any]] = {}
    for row in _read_tsv(path):
        try:
            ratings[row["tconst"]] = {
                "imdb_rating": float(row["averageRating"]),
                "imdb_votes": int(row["numVotes"]),
            }
        except (KeyError, ValueError):
            continue
    return ratings


def load_imdb_akas(
    path: Path, by_tconst: dict[str, dict]
) -> dict[str, list[dict]]:
    """Индекс русских/альтернативных названий IMDb по нормализованному названию."""
    by_aka: dict[str, list[dict]] = defaultdict(list)
    if not path.exists():
        return by_aka
    for row in _read_tsv(path):
        candidate = by_tconst.get(row.get("titleId", ""))
        if candidate is None:
            continue
        norm = normalize_match_title(row.get("title"))
        if norm:
            by_aka[norm].append(candidate)
    return by_aka


def match_film_titles(
    titles: Iterable[str | None],
    year: int | None,
    by_year: dict[int, list[dict]],
    by_title: dict[str, list[dict]],
    *,
    by_aka: dict[str, list[dict]] | None = None,
    threshold: float = DEFAULT_THRESHOLD,
    year_tolerance: int = DEFAULT_YEAR_TOLERANCE,
) -> dict[str, Any]:
    """Найти лучшего кандидата IMDb для одного фильма.

    Возвращает словарь с ключами ``confidence`` (``high``/``ambiguous``/
    ``none``), ``candidate`` (лучший кандидат или None), ``score``,
    ``year_diff``, ``method`` и ``candidates`` (до 5 лучших).
    """
    normalized_titles = sorted(
        {normalize_match_title(title) for title in titles} - {""}
    )
    if not normalized_titles or year is None:
        return {
            "confidence": "none",
            "candidate": None,
            "score": 0.0,
            "year_diff": None,
            "method": None,
            "candidates": [],
        }

    considered: dict[str, dict[str, Any]] = {}

    def consider(candidate: dict, title_score: float, method: str) -> None:
        year_diff = abs(int(candidate["year"]) - int(year))
        if year_diff > year_tolerance:
            return
        combined = title_score - YEAR_PENALTY * year_diff
        previous = considered.get(candidate["tconst"])
        if previous is None or combined > previous["combined"]:
            considered[candidate["tconst"]] = {
                "tconst": candidate["tconst"],
                "primary_title": candidate.get("primary_title", ""),
                "original_title": candidate.get("original_title", ""),
                "year": candidate["year"],
                "title_score": round(float(title_score), 2),
                "year_diff": year_diff,
                "combined": round(float(combined), 2),
                "method": method,
            }

    # 1. Точные совпадения названий — быстро и надёжно.
    exact_tconsts: set[str] = set()
    for norm in normalized_titles:
        for candidate in by_title.get(norm, []):
            exact_tconsts.add(candidate["tconst"])
            consider(candidate, 100.0, "exact")
        for candidate in (by_aka or {}).get(norm, []):
            exact_tconsts.add(candidate["tconst"])
            consider(candidate, 100.0, "aka")

    # 2. Нечёткое сравнение только по годам рядом с годом фильма.
    for candidate_year in range(year - year_tolerance, year + year_tolerance + 1):
        for candidate in by_year.get(candidate_year, []):
            if candidate["tconst"] in exact_tconsts:
                continue
            norms = candidate.get("norms") or (
                normalize_match_title(candidate.get("primary_title")),
                normalize_match_title(candidate.get("original_title")),
            )
            norms = tuple(n for n in norms if n)
            if not norms:
                continue
            best = 0.0
            for film_title in normalized_titles:
                for cand_title in norms:
                    score = float(fuzz.ratio(film_title, cand_title))
                    if score > best:
                        best = score
            if best >= AMBIGUOUS_MIN_SCORE:
                consider(candidate, best, "fuzzy")

    ranked = sorted(
        considered.values(),
        key=lambda item: (item["combined"], item["title_score"]),
        reverse=True,
    )
    top5 = ranked[:5]
    if not ranked:
        return {
            "confidence": "none",
            "candidate": None,
            "score": 0.0,
            "year_diff": None,
            "method": None,
            "candidates": [],
        }

    best = ranked[0]
    passing = best["title_score"] >= threshold
    if not passing:
        confidence = "ambiguous" if best["title_score"] >= AMBIGUOUS_MIN_SCORE else "none"
        return {
            "confidence": confidence,
            "candidate": best if confidence == "ambiguous" else None,
            "score": best["title_score"],
            "year_diff": best["year_diff"],
            "method": best["method"],
            "candidates": top5,
        }

    margin = (
        best["combined"] - ranked[1]["combined"] if len(ranked) > 1 else 999.0
    )
    confidence = "high" if margin >= MARGIN else "ambiguous"
    return {
        "confidence": confidence,
        "candidate": best,
        "score": best["title_score"],
        "year_diff": best["year_diff"],
        "method": best["method"],
        "candidates": top5,
    }


def load_parsed_films(films_dir: Path) -> list[dict[str, Any]]:
    films: list[dict[str, Any]] = []
    for path in sorted(films_dir.glob("*.json")):
        try:
            films.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            print(f"Пропущен повреждённый файл {path}", file=sys.stderr)
    return films


def _load_overrides(path: Path) -> dict[int, str]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    mapping: dict[int, str] = {}
    if isinstance(payload, dict):
        for key, value in payload.items():
            match = re.search(r"tt\d+", str(value))
            if str(key).isdigit() and match:
                mapping[int(key)] = match.group(0)
    return mapping


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument(
        "--year-tolerance", type=int, default=DEFAULT_YEAR_TOLERANCE
    )
    parser.add_argument("--films-dir", type=Path, default=FILMS_DIR)
    parser.add_argument(
        "--basics", type=Path, default=IMDB_DIR / "title.basics.movies.tsv"
    )
    parser.add_argument(
        "--ratings", type=Path, default=IMDB_DIR / "title.ratings.movies.tsv"
    )
    parser.add_argument(
        "--akas", type=Path, default=IMDB_DIR / "title.akas.ru.tsv"
    )
    parser.add_argument("--output", type=Path, default=RAW_DIR / "matched.json")
    parser.add_argument(
        "--ambiguous",
        type=Path,
        default=RAW_DIR / "ambiguous_matches.json",
    )
    parser.add_argument(
        "--overrides",
        type=Path,
        default=DATA_DIR / "seed" / "match_overrides.json",
    )
    args = parser.parse_args()

    for required in (args.basics, args.ratings):
        if not required.exists():
            print(
                f"Нет {required} — сначала запустите "
                "scripts/load_imdb_datasets.py",
                file=sys.stderr,
            )
            return 2

    films = load_parsed_films(args.films_dir)
    if not films:
        print(
            "Нет разобранных фильмов — сначала запустите "
            "scripts/parse_kinopoisk.py",
            file=sys.stderr,
        )
        return 2

    print("Загрузка IMDb-фильмов...", flush=True)
    by_year, by_title, by_tconst = load_imdb_movies(args.basics)
    ratings = load_imdb_ratings(args.ratings)
    by_aka = load_imdb_akas(args.akas, by_tconst)
    overrides = _load_overrides(args.overrides)
    print(
        f"IMDb: {len(by_tconst)} фильмов, рейтингов {len(ratings)}, "
        f"альт. названий {sum(len(v) for v in by_aka.values())}",
        flush=True,
    )

    matched: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    for film in films:
        kp_id = int(film["kinopoisk_id"])
        result = match_film_titles(
            [film.get("title_original"), film.get("title_ru")],
            film.get("year"),
            by_year,
            by_title,
            by_aka=by_aka,
            threshold=args.threshold,
            year_tolerance=args.year_tolerance,
        )
        candidate = result["candidate"]
        confidence = result["confidence"]
        method = result["method"]
        resolved_imdb_id: str | None = None
        resolution: str | None = None

        # Ничью по названию/году разрешаем по числу голосов IMDb
        # (популярный фильм почти всегда и есть нужный).
        if confidence == "ambiguous" and candidate:
            passing = [
                item
                for item in result["candidates"]
                if item["title_score"] >= args.threshold
            ]
            direct = [item for item in passing if item["method"] == "exact"]
            pool = direct or passing
            chosen = None
            if len(pool) == 1:
                chosen = pool[0]
                resolution = "direct_title"
            elif len(pool) >= 2:
                pool.sort(
                    key=lambda item: ratings.get(item["tconst"], {}).get(
                        "imdb_votes", 0
                    ),
                    reverse=True,
                )
                votes_first = ratings.get(pool[0]["tconst"], {}).get(
                    "imdb_votes", 0
                )
                votes_second = ratings.get(pool[1]["tconst"], {}).get(
                    "imdb_votes", 0
                )
                if votes_first > 0 and (
                    votes_second == 0 or votes_first >= 2 * votes_second
                ):
                    chosen = pool[0]
                    resolution = "votes"
            if chosen is not None:
                candidate = chosen
                confidence = "high"
                method = chosen["method"] if resolution == "direct_title" else "vote_tiebreak"
                resolved_imdb_id = chosen["tconst"]
                ambiguous.append(
                    {
                        "kinopoisk_id": kp_id,
                        "title_ru": film.get("title_ru"),
                        "title_original": film.get("title_original"),
                        "year": film.get("year"),
                        "best_score": result["score"],
                        "year_diff": result["year_diff"],
                        "method": result["method"],
                        "resolved_imdb_id": resolved_imdb_id,
                        "resolution": resolution,
                        "candidates": result["candidates"],
                    }
                )

        if kp_id in overrides:
            imdb_id = overrides[kp_id]
            manual_candidate = by_tconst.get(imdb_id) or {
                "tconst": imdb_id,
                "primary_title": "",
                "original_title": "",
                "year": None,
            }
            candidate = {
                "tconst": imdb_id,
                "primary_title": manual_candidate.get("primary_title", ""),
                "original_title": manual_candidate.get("original_title", ""),
                "year": manual_candidate.get("year"),
                "title_score": None,
                "year_diff": None,
                "method": "manual",
                "combined": None,
            }
            confidence = "high"
            method = "manual"

        if confidence == "high" and candidate:
            imdb_id = candidate["tconst"]
            rating = ratings.get(imdb_id, {})
            matched.append(
                {
                    "kinopoisk_id": kp_id,
                    "imdb_id": imdb_id,
                    "title_ru": film.get("title_ru"),
                    "title_original": film.get("title_original"),
                    "year": film.get("year"),
                    "imdb_primary_title": candidate.get("primary_title"),
                    "imdb_original_title": candidate.get("original_title"),
                    "imdb_year": candidate.get("year"),
                    "title_score": candidate.get("title_score"),
                    "year_diff": candidate.get("year_diff"),
                    "method": method,
                    "confidence": "high",
                    "imdb_rating": rating.get("imdb_rating"),
                    "imdb_votes": rating.get("imdb_votes"),
                }
            )
            continue

        if confidence == "ambiguous" and candidate:
            ambiguous.append(
                {
                    "kinopoisk_id": kp_id,
                    "title_ru": film.get("title_ru"),
                    "title_original": film.get("title_original"),
                    "year": film.get("year"),
                    "best_score": result["score"],
                    "year_diff": result["year_diff"],
                    "method": result["method"],
                    "resolved_imdb_id": resolved_imdb_id,
                    "resolution": resolution,
                    "candidates": result["candidates"],
                }
            )
        else:
            unmatched.append(
                {
                    "kinopoisk_id": kp_id,
                    "title_ru": film.get("title_ru"),
                    "title_original": film.get("title_original"),
                    "year": film.get("year"),
                }
            )

        if kp_id % 50 == 0:
            print(
                f"Обработано {kp_id}: совпадений {len(matched)}, "
                f"спорных {len(ambiguous)}, без пары {len(unmatched)}",
                flush=True,
            )

    # Защита от дублей: один IMDb-фильм не может соответствовать двум
    # строкам movies (ограничение UNIQUE в схеме).
    priority = {
        "manual": 0,
        "exact": 1,
        "aka": 2,
        "fuzzy": 3,
        "vote_tiebreak": 4,
    }
    best_by_imdb: dict[str, dict[str, Any]] = {}
    for item in matched:
        current = best_by_imdb.get(item["imdb_id"])
        if current is None:
            best_by_imdb[item["imdb_id"]] = item
            continue
        new_key = (
            priority.get(item.get("method"), 9),
            -float(item.get("title_score") or 0),
            int(item.get("year_diff") or 0),
        )
        old_key = (
            priority.get(current.get("method"), 9),
            -float(current.get("title_score") or 0),
            int(current.get("year_diff") or 0),
        )
        if new_key < old_key:
            best_by_imdb[item["imdb_id"]] = item
    duplicates = [
        item for item in matched if best_by_imdb.get(item["imdb_id"]) is not item
    ]
    if duplicates:
        matched = [
            item for item in matched if best_by_imdb.get(item["imdb_id"]) is item
        ]
        kept_ids = {item["imdb_id"] for item in matched}
        for item in duplicates:
            ambiguous.append(
                {
                    "kinopoisk_id": item["kinopoisk_id"],
                    "title_ru": item.get("title_ru"),
                    "title_original": item.get("title_original"),
                    "year": item.get("year"),
                    "reason": "duplicate_imdb_id",
                    "resolved_imdb_id": None,
                    "resolution": None,
                    "candidates": [],
                }
            )
            unmatched.append(
                {
                    "kinopoisk_id": item["kinopoisk_id"],
                    "title_ru": item.get("title_ru"),
                    "title_original": item.get("title_original"),
                    "year": item.get("year"),
                    "reason": "duplicate_imdb_id",
                }
            )

    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "threshold": args.threshold,
        "year_tolerance": args.year_tolerance,
        "total_films": len(films),
        "count": len(matched),
        "matched_percent": round(100 * len(matched) / max(len(films), 1), 2),
        "items": matched,
        "unmatched": unmatched,
        "ambiguous_count": len(ambiguous),
        "ambiguous_resolved": sum(
            1 for item in ambiguous if item.get("resolved_imdb_id")
        ),
        "ambiguous_resolved_by_votes": sum(
            1 for item in ambiguous if item.get("resolution") == "votes"
        ),
        "ambiguous_unresolved": sum(
            1 for item in ambiguous if not item.get("resolved_imdb_id")
        ),
    }
    write_json(args.output, payload)
    write_json(
        args.ambiguous,
        {
            "generated_at": payload["generated_at"],
            "count": len(ambiguous),
            "resolved_by_votes": payload["ambiguous_resolved_by_votes"],
            "unresolved": payload["ambiguous_unresolved"],
            "items": ambiguous,
        },
    )
    print(
        f"Сопоставлено {len(matched)} из {len(films)} "
        f"({payload['matched_percent']}%); спорных {len(ambiguous)}, "
        f"без пары {len(unmatched)}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
