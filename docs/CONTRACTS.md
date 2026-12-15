# Контракты проекта movie-top500

Зафиксировано на неделе 1. Владелец схемы `movies.db` и слоя данных —
Разработчик 1 (данные и ядро). Владелец `user.db`, UI и сборки —
Разработчик 2. Контракты можно менять только по согласованию обоих
участников.

## 1. Файлы и пути

| Что | Путь | Владелец |
|---|---|---|
| База фильмов | `data/movies.db` | Разработчик 1 |
| Постеры | `data/posters/<imdb_id>.jpg` (в `movies.poster_path` — относительный путь) | Разработчик 1 |
| Сырые данные | `data/raw/` (в git не попадают) | Разработчик 1 |
| Пользовательская БД | `%APPDATA%\MovieTop500\user.db` | Разработчик 2 |

Функции путей (модуль `app/paths.py`, контракт Разработчика 2):

```python
get_data_dir() -> pathlib.Path        # data/ рядом с проектом или в sys._MEIPASS
get_movies_db_path() -> pathlib.Path  # get_data_dir() / "movies.db"
get_posters_dir() -> pathlib.Path     # get_data_dir() / "posters"
get_user_data_dir() -> pathlib.Path   # %APPDATA%\MovieTop500, создаёт папку
get_user_db_path() -> pathlib.Path    # get_user_data_dir() / "user.db"
```

## 2. Схема `movies.db`

Инициализация: `app.models.database.create_database(path)` или
`initialize_database(conn)`. Соединение: `get_connection(path)` (row_factory
`sqlite3.Row`, включены внешние ключи, зарегистрирована SQL-функция
`normalize()` для регистронезависимого поиска по кириллице).

### movies

| Поле | Тип | Примечание |
|---|---|---|
| `id` | INTEGER PK AUTOINCREMENT | внутренний ID |
| `title_ru` | TEXT NOT NULL | русское название |
| `title_original` | TEXT | оригинальное название |
| `year` | INTEGER | год выпуска |
| `description` | TEXT | описание |
| `poster_path` | TEXT | относительный путь к постеру |
| `trailer_youtube_id` | TEXT | YouTube ID или NULL |
| `kinopoisk_id` | INTEGER UNIQUE | может быть NULL |
| `imdb_id` | TEXT UNIQUE | `tt…`, может быть NULL |
| `kp_rating` | REAL 0..10 | рейтинг Кинопоиска |
| `kp_votes` | INTEGER >= 0 | число оценок Кинопоиска |
| `imdb_rating` | REAL 0..10 | рейтинг IMDb |
| `imdb_votes` | INTEGER >= 0 | число оценок IMDb |
| `own_rating` | REAL 0..10 | собственный рейтинг (см. раздел 4) |
| `runtime_minutes` | INTEGER | длительность |
| `slug` | TEXT | человекочитаемый идентификатор |
| `updated_at` | TEXT | ISO-дата обновления |

### Остальные таблицы

* `genres` — `id` PK, `name` UNIQUE.
* `movie_genres` — связь many-to-many: `movie_id` → `movies.id`,
  `genre_id` → `genres.id`, PK `(movie_id, genre_id)`, `ON DELETE CASCADE`.
* `people` — `id` PK, `name_ru` NOT NULL, `name_en`, `imdb_id` UNIQUE,
  `kinopoisk_id` UNIQUE.
* `movie_cast` — `movie_id` → `movies.id`, `person_id` → `people.id`,
  `character_name`, `ordering` (порядок в титрах), PK
  `(movie_id, person_id)`.
* `import_meta` — `key` PK, `value` NOT NULL, `updated_at`; дата снапшота
  источников, версия импорта и т.п.

Индексы: `movies(year)`, `movies(kp_rating)`, `movies(imdb_rating)`,
`movies(own_rating)`, `movie_genres(genre_id)`, `movie_cast(person_id)`,
`people(name_ru)`, `people(name_en)`.

## 3. Python-контракт (модуль `app/models/dataclasses.py`)

* `MovieFilter`: `query=""`, `genre_id=None`, `year_from=None`,
  `year_to=None`, `min_rating=None`, `actor_id=None`,
  `sort="own_rating_desc"`, `page=1`, `limit=50`, `favorites_only=False`.
* Допустимые `sort`: `own_rating_desc`, `kp_rating_desc`,
  `imdb_rating_desc`, `title_asc`, `title_desc`, `year_desc`, `year_asc`.
* `min_rating` применяется к `own_rating`; фильмы без `own_rating` не
  проходят этот фильтр.
* `favorites_only` в `MovieRepository` не учитывается: Разработчик 2
  обрабатывает его на уровне `user.db`.
* `MovieCard`: `id`, `title_ru`, `title_original`, `year`, `poster_path`,
  `kp_rating`, `imdb_rating`, `own_rating`, `genres: list[str]`.
* `MovieDetail(MovieCard)`: дополнительно `description`,
  `trailer_youtube_id`, `kinopoisk_id`, `imdb_id`, `kp_votes`,
  `imdb_votes`, `runtime_minutes`, `slug`, `updated_at`,
  `cast: list[CastMember]`.
* `CastMember`: `person: Person`, `character_name`, `ordering`.
* `Person`: `id`, `name_ru`, `name_en`, `imdb_id`, `kinopoisk_id`.
* `Genre`: `id`, `name`.

`MovieRepository(db_path=None)`:

```python
get_movies(filters: MovieFilter | None = None) -> list[MovieCard]
count_movies(filters: MovieFilter | None = None) -> int
get_movie(movie_id: int) -> MovieDetail | None
get_genres() -> list[Genre]
get_years_range() -> tuple[int, int]      # (0, 0), если фильмов с годом нет
search_actors(query: str) -> list[Person] # пустой запрос → []
get_actor(person_id: int) -> Person | None
get_actor_films(person_id: int) -> list[MovieCard]  # сортировка: год по убыванию
```

Некорректные `page`, `limit` (< 1) или неизвестный `sort` вызывают
`ValueError`. Репозиторий поддерживает `with MovieRepository(...) as repo:`.

`UserRepository` (владелец — Разработчик 2, файл
`app/models/user_repository.py`):

```python
is_favorite(movie_id: int) -> bool
add_favorite(movie_id: int) -> None
remove_favorite(movie_id: int) -> None
get_favorite_ids() -> set[int]
get_rating(movie_id: int) -> int | None
set_rating(movie_id: int, score: int) -> None
clear_rating(movie_id: int) -> None
```

## 4. Собственный рейтинг (`app/services/rating_service.py`)

```
Bayesian(R, v) = (v / (v + m)) * R + (m / (v + m)) * C
own_rating = 0.5 * Bayesian(Кинопоиск) + 0.5 * Bayesian(IMDb)
m = 1000, C = 7.0
```

Поведение при неполных данных: если у источника нет рейтинга или
`votes <= 0`, его Bayesian-оценка равна `None`. Если доступны оба
источника — берётся среднее 0.5/0.5; если только один — его оценка;
если данных нет — `None`. Рейтинги вне 0..10 и отрицательные голоса
вызывают `ValueError`.

## 5. Формат данных

* Рейтинги — `float` 0..10; голоса — `int >= 0`.
* Трейлер — YouTube ID или `NULL`.
* Даты — ISO-строки (`YYYY-MM-DDTHH:MM:SS`).
* Все отображаемые строки интерфейса — на русском.

## 6. Git

* `main` — стабильная ветка; слияние раз в неделю.
* `data` — ветка Разработчика 1.
* `ui` — ветка Разработчика 2.
