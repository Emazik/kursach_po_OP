# movie-top500

Настольное приложение (PySide6) для работы с подборкой 500 фильмов: просмотр
карточек, поиск и фильтры, рейтинги, актёры и трейлеры.

**Статус:** реализованы обе части проекта:

* **данные и ядро:** скрипты сбора/обработки данных, `data/movies.db` на
  500 фильмов, постеры, трейлеры (YouTube), `MovieRepository`, `RatingService`,
  тесты ядра;
* **интерфейс и сборка:** PySide6-окно, каталог, фильтры, карточка фильма,
  окно актёра, трейлер, избранное и оценки в `user.db`, сборка `.exe`.

Контракты зафиксированы в `docs/CONTRACTS.md`, отчёт о качестве данных —
в `docs/DATA_QUALITY.md`.

## Что реализовано

* тёмный русскоязычный интерфейс на PySide6;
* каталог фильмов с постерами, рейтингом сайта и пользовательской оценкой;
* адаптивная сетка карточек: число колонок подстраивается под ширину окна;
* поиск по названию, множественный выбор жанров, фильтр по году;
* сортировка по рейтингам, названию и году;
* поиск по актёру с подсказками и фильмографией;
* карточка фильма: описание, длительность, жанры, рейтинги Кинопоиска, IMDb
  и собственный рейтинг;
* встроенный трейлер через `QWebEngineView` (YouTube iframe) с запасной
  кнопкой открытия в браузере;
* список актёров с ролями и переход к фильмографии актёра;
* избранное и оценки 1–10 в отдельной пользовательской БД
  `%APPDATA%\MovieTop500\user.db`;
* режим «Только избранное»;
* сборка `data/movies.db` примерно на 500 фильмов (499 после удаления дубля),
  постеры 200×300 JPEG,
  трейлеры, жанры, актёры и роли;
* сопоставление Кинопоиск ↔ IMDb (98,2 % фильмов), обновление рейтингов
  без дублей, тесты ядра и UI-smoke-тесты;
* сборка одним файлом `MovieTop500.exe` через PyInstaller (`--onefile`).

## Структура

```
movie-top500/
├── app/
│   ├── main.py              # точка входа
│   ├── paths.py             # пути к данным, ресурсам и user.db
│   ├── ui/                  # главное окно, панель фильтров, карточки, диалоги
│   ├── models/              # БД, репозиторий, датаклассы, user_repository
│   ├── services/            # рейтинги, поиск, кэш изображений
│   └── resources/           # стили, иконки, HTML шаблон трейлера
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
│   ├── seed/                # match_overrides.json и исходные данные
│   ├── raw/                 # сырые данные (в git не попадают)
│   ├── posters/             # постеры 200×300 JPEG (<imdb_id>.jpg)
│   └── movies.db            # база на 500 фильмов
├── tests/                   # тесты ядра, UserRepository и UI
├── requirements.txt
├── movie_top500.spec        # конфиг PyInstaller (onefile)
├── build.bat                # сборка MovieTop500.exe
├── run.bat                  # запуск приложения
├── pytest.ini
└── README.md
```

## Установка и запуск

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
run.bat
```

База `data/movies.db` и постеры `data/posters/` уже входят в репозиторий.
Если их нет, подготовьте данные скриптами из раздела «Сбор данных» ниже.

## Тесты

```bat
pytest
```

* тесты ядра: рейтинг, репозиторий, фильтрация, сопоставление, сборка БД,
  обновление рейтингов;
* тесты `UserRepository`: избранное и оценки, сохранение между запусками;
* UI-smoke-тесты запускаются в offscreen-режиме Qt и проверяют каталог,
  фильтры, поиск по актёру, избранное, карточку фильма и актёра.

## Сбор данных (Разработчик 1)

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
   (с учётом альтернативных названий) и году ±2; спорные совпадения —
   в `data/raw/ambiguous_matches.json`, ручные исправления — в
   `data/seed/match_overrides.json`.
5. `load_imdb_datasets.py --cast` — фильтрация актёров IMDb для
   сопоставленных фильмов (дополняет роли и IMDb-ID актёров).
6. `build_db.py` — скачивает и сжимает постеры, ищет трейлеры на YouTube
   (кэш `data/raw/trailers.json`) и собирает `data/movies.db`.
   Удобные режимы: `--trailers-only`, `--skip-trailers`, `--skip-posters`.
7. `update_ratings.py` — обновляет рейтинги существующих строк без
   создания дублей (`--source both|kp|imdb`, `--dry-run`, `--limit`).

## Сборка в один `.exe`

Перед сборкой должны быть готовы `data/movies.db` и `data/posters/` —
они упаковываются внутрь исполняемого файла.

```bat
build.bat
```

или вручную:

```bat
python -m PyInstaller --noconfirm --clean movie_top500.spec
```

Результат: `dist\MovieTop500.exe`. Пользовательские данные (избранное и
оценки) хранятся отдельно в `%APPDATA%\MovieTop500\user.db` и не теряются
при перезапуске или обновлении `.exe`.

## Данные

В git хранятся итоговые `data/movies.db` и `data/posters/*.jpg` — они нужны
интерфейсу и сборке `.exe`. Содержимое `data/raw/` (скачанные IMDb-датасеты,
сырые HTML и промежуточные JSON) в git не попадает; его можно восстановить
скриптами из раздела выше.
