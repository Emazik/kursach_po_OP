# movie-top500

Настольное приложение (PySide6) для работы с подборкой 500 фильмов:
просмотр карточек, поиск и фильтры, рейтинги, актёры и трейлеры.

**Статус:** часть «Разработчик 1 — данные и ядро» реализована:
скрипты сбора/обработки данных, `data/movies.db` на 500 фильмов,
постеры, трейлеры (YouTube), слой доступа к данным и тесты ядра.
Интерфейс и сборка `.exe` — зона Разработчика 2.
Контракты зафиксированы в `docs/CONTRACTS.md`, отчёт о качестве
данных — в `docs/DATA_QUALITY.md`.

## Структура

```
movie-top500/
├── app/
│   ├── main.py              # точка входа
│   ├── ui/                  # главное окно, панели, карточки, диалоги
│   ├── models/              # БД, репозиторий, датаклассы, user_repository
│   ├── services/            # рейтинги, поиск, кэш изображений
│   ├── paths.py             # пути к data/ и %APPDATA% (контракт Разработчика 2)
│   └── resources/           # стили, иконки, HTML трейлера
├── scripts/
│   ├── collect_top500.py    # список 500 фильмов Кинопоиска
│   ├── parse_kinopoisk.py   # парсинг страниц фильмов
│   ├── load_imdb_datasets.py# загрузка/фильтрация IMDb datasets
│   ├── match_movies.py      # сопоставление Кинопоиск ↔ IMDb
│   ├── build_db.py          # постеры, трейлеры, сборка movies.db
│   ├── update_ratings.py    # обновление рейтингов без дублей
│   └── kinopoisk_common.py  # общие функции сборщиков
├── docs/
│   ├── CONTRACTS.md         # согласованные контракты данных и API
│   └── DATA_QUALITY.md      # статистика и проблемы данных
├── data/
│   ├── seed/                # исходные данные (в git)
│   ├── raw/                 # сырые данные (в git не попадают)
│   ├── posters/             # постеры 200×300 JPEG (<imdb_id>.jpg)
│   └── movies.db            # база на 500 фильмов
├── tests/                   # тесты
├── requirements.txt
├── movie_top500.spec        # конфиг PyInstaller
├── run.bat                  # запуск приложения
├── pytest.ini
└── README.md
```

## Запуск приложения

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
run.bat
```

Приложение запускает Разработчик 2; пока UI находится в разработке,
`run.bat` может завершаться ошибкой.

## Тесты

```bat
pytest
```

## Сбор данных (Часть Разработчика 1)

Скрипты используют Playwright (куки Кинопоиска через Chrome/Edge; при их
отсутствии — `python -m playwright install chromium`), `requests`,
`BeautifulSoup4`, `rapidfuzz`, `Pillow`, `yt-dlp`.

```bat
python scripts/collect_top500.py
python scripts/parse_kinopoisk.py
python scripts/load_imdb_datasets.py
python scripts/match_movies.py
python scripts/load_imdb_datasets.py --cast
python scripts/build_db.py
python scripts/update_ratings.py --source imdb
pytest
```

Порядок и результаты шагов:

1. `collect_top500.py` — 10 страниц рейтинга Кинопоиска → `data/raw/top500.json`.
2. `parse_kinopoisk.py` — страницы 500 фильмов → `data/raw/kinopoisk/films/*.json`
   и кэш HTML `data/raw/kinopoisk/html/*.html.gz`.
3. `load_imdb_datasets.py` — скачивает официальные IMDb datasets
   (`title.basics`, `title.ratings`, `title.principals`, `name.basics`,
   `title.akas`) и собирает компактные выборки в `data/raw/imdb/`.
4. `match_movies.py` — сопоставление по точному и нечёткому названию
   (с учётом альтернативных названий) + год ±1; спорные совпадения —
   в `data/raw/ambiguous_matches.json`, ручные исправления — в
   `data/raw/match_overrides.json`.
5. `load_imdb_datasets.py --cast` — фильтрация актёров IMDb для
   сопоставленных фильмов (дополняет роли/IMDb-ID актёров).
6. `build_db.py` — скачивает/сжимает постеры, ищет трейлеры на YouTube
   (кэш `data/raw/trailers.json`) и собирает `data/movies.db`.
   Удобные режимы: `--trailers-only`, `--skip-trailers`, `--skip-posters`.
7. `update_ratings.py` — обновляет рейтинги существующих строк без
   создания дублей (`--source both|kp|imdb`, `--dry-run`, `--limit`).

## Данные

В git хранятся итоговые `data/movies.db` и `data/posters/*.jpg` — они нужны
интерфейсу и сборке `.exe`. Содержимое `data/raw/` (скачанные IMDb-датасеты,
сырые HTML и промежуточные JSON) в git не попадает; его можно восстановить
скриптами из раздела выше.
