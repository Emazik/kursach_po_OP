"""Общие функции для скриптов сбора данных Кинопоиска.

Кинопоиск отдаёт обычным HTTP-клиентам JS-заглушку антибота, поэтому
куки получаются один раз через Playwright (Chrome/Edge), после чего
страницы можно скачивать через ``requests`` с этими куками.
"""
from __future__ import annotations

import gzip
import json
import random
import re
import time
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
KP_RAW_DIR = RAW_DIR / "kinopoisk"

KP_BASE_URL = "https://www.kinopoisk.ru"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)
ANTIBOT_MARKER = "sso.kinopoisk.ru/install"


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def polite_sleep(delay_min: float = 1.0, delay_max: float = 2.0) -> None:
    """Случайная задержка между запросами (по плану 1–2 секунды)."""
    time.sleep(random.uniform(delay_min, delay_max))


def looks_like_challenge(html: str) -> bool:
    """True, если вместо страницы пришла JS-заглушка антибота/капчи."""
    if ANTIBOT_MARKER in html:
        return True
    low = html.lower()
    if "__ssr_initial_data" in html:
        return False
    if "smartcaptcha" in low or "showcaptcha" in low:
        return True
    if "<body></body>" in html and len(html) < 20_000:
        return True
    return False


def fetch_browser_cookies(headless: bool = True) -> list[dict[str, Any]]:
    """Получить куки Кинопоиска через реальный браузер (Playwright).

    Используется установленный Chrome или Edge; если их нет — встроенный
    Chromium Playwright (должен быть установлен командой
    ``python -m playwright install chromium``).
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - зависит от окружения
        raise RuntimeError(
            "Нужен Playwright: pip install playwright "
            "(и браузер Chrome/Edge или `python -m playwright install chromium`)"
        ) from exc

    with sync_playwright() as playwright:
        browser = None
        last_error: Exception | None = None
        for channel in ("chrome", "msedge", None):
            try:
                if channel is None:
                    browser = playwright.chromium.launch(headless=headless)
                else:
                    browser = playwright.chromium.launch(
                        channel=channel, headless=headless
                    )
                break
            except Exception as exc:  # noqa: BLE001 - пробуем следующий браузер
                last_error = exc
        if browser is None:
            raise RuntimeError(f"Не удалось запустить браузер: {last_error}")
        try:
            context = browser.new_context(
                locale="ru-RU",
                user_agent=USER_AGENT,
                viewport={"width": 1440, "height": 900},
            )
            page = context.new_page()
            page.goto(
                f"{KP_BASE_URL}/lists/movies/top500/",
                wait_until="domcontentloaded",
                timeout=90_000,
            )
            page.wait_for_timeout(6_000)
            return context.cookies()
        finally:
            browser.close()


class KinopoiskClient:
    """HTTP-клиент Кинопоиска с куками браузера и обновлением при заглушке."""

    def __init__(self, headless: bool = True) -> None:
        self.headless = headless
        self.session = requests.Session()
        self._set_cookies(fetch_browser_cookies(headless=headless))

    def _set_cookies(self, cookies: list[dict[str, Any]]) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,"
                    "image/avif,image/webp,*/*;q=0.8"
                ),
                "Referer": f"{KP_BASE_URL}/",
            }
        )
        for cookie in cookies:
            self.session.cookies.set(
                cookie["name"],
                cookie["value"],
                domain=cookie["domain"],
                path=cookie["path"],
            )

    def refresh_cookies(self) -> None:
        self._set_cookies(fetch_browser_cookies(headless=self.headless))

    def get(self, url: str, timeout: int = 60) -> str:
        """Скачать страницу; при антибот-заглушке обновить куки и повторить."""
        for attempt in (1, 2):
            response = self.session.get(url, timeout=timeout)
            response.raise_for_status()
            html = response.text
            if not looks_like_challenge(html):
                return html
            if attempt == 1:
                self.refresh_cookies()
        raise RuntimeError(f"Кинопоиск вернул антибот-заглушку: {url}")


def parse_ssr_apollo(html: str) -> dict[str, Any]:
    """Извлечь ``apolloState`` из скрипта ``window.Ya.__ssr_initial_data``."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("script"):
        text = tag.string or tag.get_text() or ""
        if "__ssr_initial_data" not in text:
            continue
        marker = re.search(r"__ssr_initial_data\s*=\s*", text)
        if not marker:
            continue
        decoder = json.JSONDecoder()
        try:
            data, _ = decoder.raw_decode(text[marker.end():].lstrip())
        except json.JSONDecodeError:
            continue
        apollo = data.get("apolloState")
        if isinstance(apollo, dict):
            return apollo
    return {}


def parse_ld_json(html: str) -> list[dict[str, Any]]:
    """Вернуть все JSON-LD-объекты со страницы."""
    result: list[dict[str, Any]] = []
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(data, dict):
            result.append(data)
    return result


def save_gzip_text(path: Path, text: str) -> None:
    ensure_dir(path.parent)
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(text)


def write_json(path: Path, data: Any) -> None:
    ensure_dir(path.parent)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
