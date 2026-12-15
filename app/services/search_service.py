"""Нормализация строк для поиска и фильтрации фильмов.

SQLite не умеет регистронезависимо сравнивать кириллицу средствами
``LIKE``/``lower()``, поэтому:

* в Python строки нормализуются функцией :func:`normalize_text`;
* на каждом соединении SQLite регистрируется функция ``normalize()``
  (см. :func:`app.models.database.get_connection`);
* запросы используют ``normalize(column) LIKE ?`` с экранированием
  символов ``%`` и ``_``.
"""
from __future__ import annotations


def normalize_text(text: str | None) -> str:
    """Привести строку к нижнему регистру, заменить ё на е и сжать пробелы."""
    if not text:
        return ""
    text = text.replace("ё", "е").replace("Ё", "Е")
    return " ".join(text.casefold().split())


def escape_like(text: str) -> str:
    """Экранировать спецсимволы LIKE (``%``, ``_`` и ``\\``)."""
    return (
        text.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def like_pattern(query: str) -> str:
    """Построить шаблон для поиска подстроки (``LIKE ... ESCAPE '\\'``)."""
    return f"%{escape_like(normalize_text(query))}%"
