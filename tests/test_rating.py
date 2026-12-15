"""Тесты формулы собственного рейтинга."""
from __future__ import annotations

import pytest

from app.services.rating_service import (
    BAYESIAN_C,
    BAYESIAN_M,
    RatingService,
    bayesian_rating,
)


def test_constants():
    assert BAYESIAN_M == 1000.0
    assert BAYESIAN_C == 7.0
    assert RatingService.M == 1000.0
    assert RatingService.C == 7.0


def test_bayesian_matches_formula():
    expected = (2000 / (2000 + 1000)) * 8.0 + (1000 / (2000 + 1000)) * 7.0
    assert bayesian_rating(8.0, 2000) == pytest.approx(expected)


def test_bayesian_small_votes_pull_to_c():
    # При 10 голосах оценка почти равна C=7.0.
    score = bayesian_rating(10.0, 10)
    assert score == pytest.approx((10 / 1010) * 10.0 + (1000 / 1010) * 7.0)


def test_bayesian_no_votes_or_rating_returns_none():
    assert bayesian_rating(8.0, 0) is None
    assert bayesian_rating(8.0, None) is None
    assert bayesian_rating(None, 1000) is None
    assert bayesian_rating(None, None) is None


def test_bayesian_validation():
    with pytest.raises(ValueError):
        bayesian_rating(11.0, 100)
    with pytest.raises(ValueError):
        bayesian_rating(-0.1, 100)
    with pytest.raises(ValueError):
        bayesian_rating(8.0, -1)


def test_own_rating_both_sources():
    kp = (100000 / 101000) * 8.5 + (1000 / 101000) * 7.0
    imdb = (200000 / 201000) * 8.7 + (1000 / 201000) * 7.0
    assert RatingService.compute_own_rating(
        8.5, 100000, 8.7, 200000
    ) == pytest.approx(0.5 * kp + 0.5 * imdb)


def test_own_rating_single_source():
    kp = bayesian_rating(8.0, 5000)
    assert RatingService.compute_own_rating(8.0, 5000, None, None) == pytest.approx(kp)
    assert RatingService.compute_own_rating(None, None, 8.0, 5000) == pytest.approx(kp)


def test_own_rating_no_data():
    assert RatingService.compute_own_rating(None, None, None, None) is None
    assert RatingService.compute_own_rating(8.0, 0, 8.0, 0) is None
