"""Расчёт собственного рейтинга фильма.

Формула из плана проекта:

    Bayesian(R, v) = (v / (v + m)) * R + (m / (v + m)) * C
    own_rating = 0.5 * Bayesian(Кинопоиск) + 0.5 * Bayesian(IMDb)

Константы: ``m = 1000``, ``C = 7.0``.
"""
from __future__ import annotations

BAYESIAN_M: float = 1000.0
BAYESIAN_C: float = 7.0


def bayesian_rating(
    rating: float | None,
    votes: int | None,
    *,
    m: float = BAYESIAN_M,
    c: float = BAYESIAN_C,
) -> float | None:
    """Байесовски сглаженный рейтинг одного источника.

    Возвращает ``None``, если рейтинга нет или нет голосов (``votes <= 0``).
    Некорректные значения (рейтинг вне 0..10, отрицательные голоса,
    отрицательные ``m``/``c``) вызывают ``ValueError``.
    """
    if rating is not None and not 0.0 <= rating <= 10.0:
        raise ValueError("rating должен быть в диапазоне 0..10")
    if votes is not None and votes < 0:
        raise ValueError("votes не может быть отрицательным")
    if m < 0 or c < 0:
        raise ValueError("m и c не могут быть отрицательными")
    if rating is None or votes is None or votes == 0:
        return None
    return (votes / (votes + m)) * rating + (m / (votes + m)) * c


class RatingService:
    """Формула собственного рейтинга."""

    M: float = BAYESIAN_M
    C: float = BAYESIAN_C

    @classmethod
    def compute_bayesian(cls, rating: float | None, votes: int | None) -> float | None:
        return bayesian_rating(rating, votes, m=cls.M, c=cls.C)

    @classmethod
    def compute_own_rating(
        cls,
        kp_rating: float | None,
        kp_votes: int | None,
        imdb_rating: float | None,
        imdb_votes: int | None,
    ) -> float | None:
        """Среднее доступных байесовских оценок (0.5/0.5, если есть обе).

        Если присутствует только один источник — возвращается его оценка.
        Если данных нет ни по одному источнику — возвращается ``None``.
        """
        kp = cls.compute_bayesian(kp_rating, kp_votes)
        imdb = cls.compute_bayesian(imdb_rating, imdb_votes)
        scores = [score for score in (kp, imdb) if score is not None]
        if not scores:
            return None
        return sum(scores) / len(scores)
