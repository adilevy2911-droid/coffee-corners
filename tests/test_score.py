"""Tests for the coffee score (score.py). Run them with: python -m pytest"""

from datetime import datetime

import pytest

from score import coffee_score, score_reasons

WINTER_NOON = datetime(2026, 1, 14, 12)
WINTER_MORNING = datetime(2026, 1, 14, 7)
SUMMER_MORNING = datetime(2026, 8, 12, 8)
SUMMER_NOON = datetime(2026, 8, 12, 13)
SPRING_MORNING = datetime(2026, 4, 5, 9)


def test_perfect_winter_noon_scores_10():
    # Sunny, calm, warm hours, mild: base 6 + all four winter bonuses.
    assert coffee_score(WINTER_NOON, temp_c=18, wind_kmh=5, rain_chance_pct=0, cloud_cover_pct=10, shaded=False) == 10


def test_strong_wind_takes_points_off():
    # The hour that started the change: winter noon, cloudy, 26 km/h wind.
    # 6 base + 1 warm hours + 1 mild - 2 strong wind = 6 (it used to score 8).
    assert coffee_score(WINTER_NOON, temp_c=21, wind_kmh=26, rain_chance_pct=0, cloud_cover_pct=66, shaded=False) == 6


@pytest.mark.parametrize("when", [WINTER_NOON, WINTER_MORNING, SUMMER_MORNING, SUMMER_NOON, SPRING_MORNING])
@pytest.mark.parametrize("wind_kmh", [20, 26, 35, 60])
def test_windy_hours_never_score_8_or_more(when, wind_kmh):
    # Whatever the season and the rest of the weather, strong wind keeps the score below 8.
    best_otherwise = dict(temp_c=20, rain_chance_pct=0, cloud_cover_pct=0, shaded=True)
    assert coffee_score(when, wind_kmh=wind_kmh, **best_otherwise) < 8


def test_cold_winter_morning_is_marked_down():
    # 7 C at 07:00: sunny and calm (+2), but cold (-2) and outside the warm hours.
    assert coffee_score(WINTER_MORNING, temp_c=7, wind_kmh=5, rain_chance_pct=0, cloud_cover_pct=0, shaded=False) == 6


def test_summer_prefers_mornings_to_noon():
    weather = dict(temp_c=28, wind_kmh=15, rain_chance_pct=0, cloud_cover_pct=0, shaded=False)
    assert coffee_score(SUMMER_MORNING, **weather) > coffee_score(SUMMER_NOON, **weather)


def test_rain_scales_the_score_down():
    dry = coffee_score(SPRING_MORNING, temp_c=20, wind_kmh=8, rain_chance_pct=0, cloud_cover_pct=30, shaded=False)
    # 60% rain keeps (100 - 60) / (100 - 20) = half of the score.
    rainy = coffee_score(SPRING_MORNING, temp_c=20, wind_kmh=8, rain_chance_pct=60, cloud_cover_pct=30, shaded=False)
    assert dry == 10
    assert rainy == 5


def test_certain_rain_scores_0():
    assert coffee_score(WINTER_NOON, temp_c=18, wind_kmh=5, rain_chance_pct=100, cloud_cover_pct=100, shaded=False) == 0


@pytest.mark.parametrize("when", [WINTER_NOON, SUMMER_NOON, SPRING_MORNING])
@pytest.mark.parametrize("temp_c", [-5, 5, 20, 38, 45])
@pytest.mark.parametrize("wind_kmh", [0, 15, 25, 50])
def test_score_stays_between_0_and_10(when, temp_c, wind_kmh):
    score = coffee_score(when, temp_c, wind_kmh, rain_chance_pct=30, cloud_cover_pct=50, shaded=False)
    assert 0 <= score <= 10


def test_shaded_spot_can_reach_10_in_summer():
    # Shade, a breeze, a morning hour and 30 C or less: all four summer bonuses.
    shaded = coffee_score(SUMMER_MORNING, temp_c=27, wind_kmh=14, rain_chance_pct=0, cloud_cover_pct=0, shaded=True)
    open_ = coffee_score(SUMMER_MORNING, temp_c=27, wind_kmh=14, rain_chance_pct=0, cloud_cover_pct=0, shaded=False)
    assert shaded == 10
    assert open_ == 9


def test_shade_costs_the_sun_bonus_in_winter():
    # In winter you want the sun on you, so an open clearing beats a shaded grove.
    weather = dict(temp_c=18, wind_kmh=5, rain_chance_pct=0, cloud_cover_pct=10)
    assert coffee_score(WINTER_NOON, shaded=False, **weather) == 10
    assert coffee_score(WINTER_NOON, shaded=True, **weather) == 9


def test_reasons_code():
    # Winter morning, sunny, calm, mild, strong wind... calm and strong wind can't both be true,
    # so: sun yes (S), calm no (c), warm hours no (w), mild yes (M), strong wind (-G).
    assert score_reasons(WINTER_MORNING, temp_c=16, wind_kmh=22, cloud_cover_pct=10, shaded=False) == "ScwM-G"
