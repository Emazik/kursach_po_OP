#!/usr/bin/env python3
"""Сбор списка 500 лучших фильмов Кинопоиска.

Результат: ``data/raw/top500.json`` со списком
``{position, kinopoisk_id, url, title_hint}``.

Запуск:
    python scripts/collect_top500.py
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kinopoisk_common import (  # noqa: E402
    KP_RAW_DIR,
    RAW_DIR,
    KinopoiskClient,
    ensure_dir,
    polite_sleep,
    save_gzip_text,
    write_json,
)

LIST_URL = "https://www.kinopoisk.ru/lists/movies/top500/"
PER_PAGE = 50
DEFAULT_PAGES = 10
FILM_RE = re.compile(r"^/film/(\d+)/")


def list_page_url(page: int) -> str:
    return LIST_URL if page == 1 else f"{LIST_URL}?page={page}"


def parse_list_page(html: str) -> list[dict]:
    """Вернуть фильмы одной страницы в порядке показа."""
    soup = BeautifulSoup(html, "html.parser")
    names: dict[int, str] = {}
    for data in _ld_item_lists(html):
        for entry in data.get("itemListElement", []):
            item = entry.get("item") or {}
            match = re.search(r"/film/(\d+)/", str(item.get("url", "")))
            if match and item.get("name"):
                names[int(match.group(1))] = str(item["name"])

    items: list[dict] = []
    seen: set[int] = set()
    for anchor in soup.find_all("a", href=True):
        match = FILM_RE.match(anchor["href"])
        if not match:
            continue
        kinopoisk_id = int(match.group(1))
        if kinopoisk_id in seen:
            continue
        seen.add(kinopoisk_id)
        text = anchor.get_text(" ", strip=True)
        title_hint = names.get(kinopoisk_id)
        if not title_hint and text:
            title_hint = text.split(" , ")[0].strip()
        items.append(
            {
                "kinopoisk_id": kinopoisk_id,
                "url": f"https://www.kinopoisk.ru/film/{kinopoisk_id}/",
                "title_hint": title_hint,
            }
        )
        if len(items) == PER_PAGE:
            break
    return items


def _ld_item_lists(html: str):
    import json

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (ValueError, TypeError):
            continue
        if isinstance(data, dict) and data.get("@type") == "ItemList":
            yield data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=DEFAULT_PAGES)
    parser.add_argument("--delay", type=float, default=1.5)
    parser.add_argument("--output", type=Path, default=RAW_DIR / "top500.json")
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()

    lists_dir = ensure_dir(KP_RAW_DIR / "lists")
    client = KinopoiskClient()
    all_items: list[dict] = []
    for page in range(1, args.pages + 1):
        url = list_page_url(page)
        html = client.get(url)
        cache_path = lists_dir / f"top500_p{page:02d}.html.gz"
        if not args.no_cache:
            save_gzip_text(cache_path, html)
        page_items = parse_list_page(html)
        print(f"Страница {page}/{args.pages}: {len(page_items)} фильмов", flush=True)
        if len(page_items) != PER_PAGE:
            print(
                f"  ВНИМАНИЕ: ожидалось {PER_PAGE}, получено {len(page_items)}",
                flush=True,
            )
        base_position = len(all_items) + 1
        for offset, item in enumerate(page_items):
            item["position"] = base_position + offset
        all_items.extend(page_items)
        if page < args.pages:
            polite_sleep(min(0.5, args.delay), max(0.6, args.delay))

    payload = {
        "source": LIST_URL,
        "collected_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "count": len(all_items),
        "items": [
            {
                "position": item["position"],
                "kinopoisk_id": item["kinopoisk_id"],
                "url": item["url"],
                "title_hint": item.get("title_hint"),
            }
            for item in all_items
        ],
    }
    write_json(args.output, payload)
    print(f"Сохранено {len(all_items)} фильмов в {args.output}", flush=True)
    return 0 if len(all_items) >= 450 else 1


if __name__ == "__main__":
    raise SystemExit(main())
