#!/usr/bin/env python3
"""Загрузка и фильтрация IMDb datasets.

Официальные файлы (https://datasets.imdbws.com/):
* ``title.basics.tsv.gz``;
* ``title.ratings.tsv.gz``;
* ``title.principals.tsv.gz``;
* ``name.basics.tsv.gz``.

Компактные выборки сохраняются в ``data/raw/imdb/``:
* ``title.basics.movies.tsv`` — фильмы (movie/tvMovie);
* ``title.ratings.movies.tsv`` — рейтинги только этих фильмов;
* ``title.principals.matched.tsv`` и ``name.basics.matched.tsv`` —
  актёры/люди только для фильмов из ``data/raw/matched.json`` (после
  сопоставления).

Запуск:
    python scripts/load_imdb_datasets.py           # скачать и подготовить фильмы
    python scripts/load_imdb_datasets.py --cast    # после match_movies.py
"""
from __future__ import annotations

import argparse
import gzip
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kinopoisk_common import RAW_DIR, ensure_dir, write_json  # noqa: E402

IMDB_BASE = "https://datasets.imdbws.com/"
FILES = (
    "title.basics.tsv.gz",
    "title.ratings.tsv.gz",
    "title.principals.tsv.gz",
    "name.basics.tsv.gz",
    "title.akas.tsv.gz",
)
DOWNLOAD_DIR = RAW_DIR / "imdb" / "downloads"
WORK_DIR = RAW_DIR / "imdb"
MOVIE_TYPES = {"movie", "tvMovie"}


def download_file(name: str, *, force: bool = False) -> Path:
    ensure_dir(DOWNLOAD_DIR)
    dest = DOWNLOAD_DIR / name
    if dest.exists() and dest.stat().st_size > 1_000_000 and not force:
        print(f"{name}: уже скачан ({dest.stat().st_size / 1e6:.1f} МБ)")
        return dest
    part = dest.with_name(dest.name + ".part")
    url = IMDB_BASE + name
    print(f"Скачивание {url} ...", flush=True)
    started = time.time()
    with requests.get(
        url,
        stream=True,
        timeout=120,
        headers={"User-Agent": "Mozilla/5.0"},
    ) as response:
        response.raise_for_status()
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        next_report = 50 * 1024 * 1024
        with part.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1 << 20):
                if not chunk:
                    continue
                handle.write(chunk)
                done += len(chunk)
                if done >= next_report:
                    speed = done / max(time.time() - started, 0.01) / 1e6
                    print(
                        f"  {name}: {done / 1e6:.0f}"
                        + (f"/{total / 1e6:.0f}" if total else "")
                        + f" МБ, {speed:.1f} МБ/с",
                        flush=True,
                    )
                    next_report += 50 * 1024 * 1024
    part.replace(dest)
    print(
        f"{name}: скачан ({dest.stat().st_size / 1e6:.1f} МБ, "
        f"{time.time() - started:.0f} с)",
        flush=True,
    )
    return dest


def download_all(files: tuple[str, ...], force: bool = False) -> None:
    for name in files:
        download_file(name, force=force)


def _iter_tsv(path: Path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        for line in handle:
            fields = line.rstrip("\n").split("\t")
            if len(fields) != len(header):
                continue
            yield dict(zip(header, fields))


def prepare_movies() -> None:
    ensure_dir(WORK_DIR)
    basics_src = DOWNLOAD_DIR / "title.basics.tsv.gz"
    ratings_src = DOWNLOAD_DIR / "title.ratings.tsv.gz"
    basics_out = WORK_DIR / "title.basics.movies.tsv"
    ratings_out = WORK_DIR / "title.ratings.movies.tsv"

    tconsts: set[str] = set()
    count = 0
    with basics_out.open("w", encoding="utf-8", newline="") as out:
        out.write(
            "tconst\tprimaryTitle\toriginalTitle\tstartYear\t"
            "runtimeMinutes\tgenres\n"
        )
        for row in _iter_tsv(basics_src):
            if row["titleType"] not in MOVIE_TYPES:
                continue
            if row["isAdult"] != "0":
                continue
            start_year = row["startYear"]
            if not start_year.isdigit():
                continue
            tconst = row["tconst"]
            tconsts.add(tconst)
            count += 1
            out.write(
                "\t".join(
                    [
                        tconst,
                        row["primaryTitle"],
                        row["originalTitle"],
                        start_year,
                        row["runtimeMinutes"],
                        row["genres"],
                    ]
                )
                + "\n"
            )
    print(f"title.basics: отобрано {count} фильмов", flush=True)

    ratings_count = 0
    with ratings_out.open("w", encoding="utf-8", newline="") as out:
        out.write("tconst\taverageRating\tnumVotes\n")
        for row in _iter_tsv(ratings_src):
            if row["tconst"] not in tconsts:
                continue
            ratings_count += 1
            out.write(
                f"{row['tconst']}\t{row['averageRating']}\t{row['numVotes']}\n"
            )
    print(f"title.ratings: отобрано {ratings_count} рейтингов", flush=True)


def prepare_akas() -> None:
    """Отфильтровать альтернативные названия (RU/русский язык/кириллица).

    Файл используется для сопоставления русских названий Кинопоиска с IMDb
    (у IMDb основные названия часто английские).
    """
    src = DOWNLOAD_DIR / "title.akas.tsv.gz"
    if not src.exists():
        return
    ensure_dir(WORK_DIR)
    out_path = WORK_DIR / "title.akas.ru.tsv"
    count = 0
    with out_path.open("w", encoding="utf-8", newline="") as out:
        out.write(
            "titleId\tordering\ttitle\tregion\tlanguage\ttypes\tattributes\t"
            "isOriginalTitle\n"
        )
        for row in _iter_tsv(src):
            title = row.get("title", "")
            region = row.get("region", "")
            language = row.get("language", "")
            has_cyrillic = any("А" <= ch <= "я" or ch in "Ёё" for ch in title)
            if not (
                region in {"RU", "SU", "UA", "BY", "KZ"}
                or language == "ru"
                or has_cyrillic
            ):
                continue
            count += 1
            out.write(
                "\t".join(
                    [
                        row["titleId"],
                        row["ordering"],
                        title,
                        region,
                        language,
                        row["types"],
                        row["attributes"],
                        row["isOriginalTitle"],
                    ]
                )
                + "\n"
            )
    print(f"title.akas: отобрано {count} названий", flush=True)


def load_matched_imdb_ids(matched_path: Path) -> set[str]:
    import json

    if not matched_path.exists():
        raise RuntimeError(
            f"Нет {matched_path} — сначала запустите scripts/match_movies.py"
        )
    payload = json.loads(matched_path.read_text(encoding="utf-8"))
    items = payload.get("items", payload if isinstance(payload, list) else [])
    return {
        str(item["imdb_id"])
        for item in items
        if item.get("imdb_id") and item.get("confidence") != "ambiguous"
    }


def prepare_cast(matched_path: Path) -> None:
    tconsts = load_matched_imdb_ids(matched_path)
    if not tconsts:
        print("matched.json не содержит подтверждённых imdb_id", flush=True)
        return
    principals_src = DOWNLOAD_DIR / "title.principals.tsv.gz"
    names_src = DOWNLOAD_DIR / "name.basics.tsv.gz"
    principals_out = WORK_DIR / "title.principals.matched.tsv"
    names_out = WORK_DIR / "name.basics.matched.tsv"

    nconsts: set[str] = set()
    cast_count = 0
    with principals_out.open("w", encoding="utf-8", newline="") as out:
        out.write("tconst\tordering\tnconst\tcategory\tjob\tcharacters\n")
        for row in _iter_tsv(principals_src):
            if row["tconst"] not in tconsts:
                continue
            if row["category"] not in {"actor", "actress"}:
                continue
            nconsts.add(row["nconst"])
            cast_count += 1
            out.write(
                "\t".join(
                    [
                        row["tconst"],
                        row["ordering"],
                        row["nconst"],
                        row["category"],
                        row["job"],
                        row["characters"],
                    ]
                )
                + "\n"
            )
    print(f"title.principals: отобрано {cast_count} записей", flush=True)

    people_count = 0
    with names_out.open("w", encoding="utf-8", newline="") as out:
        out.write(
            "nconst\tprimaryName\tbirthYear\tdeathYear\t"
            "primaryProfession\tknownForTitles\n"
        )
        for row in _iter_tsv(names_src):
            if row["nconst"] not in nconsts:
                continue
            people_count += 1
            out.write(
                "\t".join(
                    [
                        row["nconst"],
                        row["primaryName"],
                        row["birthYear"],
                        row["deathYear"],
                        row["primaryProfession"],
                        row["knownForTitles"],
                    ]
                )
                + "\n"
            )
    print(f"name.basics: отобрано {people_count} человек", flush=True)
    write_json(
        WORK_DIR / "cast_summary.json",
        {
            "matched_movies": len(tconsts),
            "cast_rows": cast_count,
            "people_rows": people_count,
        },
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="перекачать файлы")
    parser.add_argument(
        "--files",
        nargs="*",
        default=list(FILES),
        choices=FILES,
        help="какие файлы скачивать (по умолчанию все)",
    )
    parser.add_argument("--download-only", action="store_true")
    parser.add_argument(
        "--skip-download", action="store_true", help="использовать уже скачанное"
    )
    parser.add_argument(
        "--cast",
        action="store_true",
        help="после match_movies.py отфильтровать principals/names",
    )
    parser.add_argument(
        "--akas",
        action="store_true",
        help="только подготовить русские альтернативные названия",
    )
    args = parser.parse_args()

    if args.akas:
        if not (DOWNLOAD_DIR / "title.akas.tsv.gz").exists():
            print("Нет скачанного title.akas.tsv.gz", file=sys.stderr)
            return 2
        prepare_akas()
        return 0

    if args.cast:
        if not (DOWNLOAD_DIR / "title.principals.tsv.gz").exists() or not (
            DOWNLOAD_DIR / "name.basics.tsv.gz"
        ).exists():
            print("Нет скачанных title.principals/name.basics", file=sys.stderr)
            return 2
        prepare_cast(RAW_DIR / "matched.json")
        return 0

    if not args.skip_download:
        download_all(tuple(args.files), force=args.force)
    if args.download_only:
        return 0
    if not (
        (DOWNLOAD_DIR / "title.basics.tsv.gz").exists()
        and (DOWNLOAD_DIR / "title.ratings.tsv.gz").exists()
    ):
        print("Нет title.basics/title.ratings", file=sys.stderr)
        return 2
    prepare_movies()
    prepare_akas()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
