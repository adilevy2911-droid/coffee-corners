"""Tests for the regions (data/regions.json and fetch_forecasts.region_of)."""

import pandas as pd
import pytest

from fetch_forecasts import REGIONS, inside, region_of

SQUARE = [[0, 0], [10, 0], [10, 10], [0, 10]]


@pytest.mark.parametrize(("lon", "lat", "expected"), [(5, 5, True), (15, 5, False), (5, -1, False), (9.9, 9.9, True)])
def test_inside_a_square(lon, lat, expected):
    assert inside(lon, lat, SQUARE) is expected


def test_inside_a_concave_shape():
    # An L shape: the notch at the top right is outside.
    l_shape = [[0, 0], [10, 0], [10, 4], [4, 4], [4, 10], [0, 10]]
    assert inside(2, 8, l_shape)
    assert not inside(8, 8, l_shape)


@pytest.mark.parametrize(
    ("name", "lat", "lon", "region"),
    [
        # The spot that showed the latitude bands were wrong: Beit She'an valley, not "the centre".
        ("מצפה ילד המדגה", 32.421, 35.541, "גליל תחתון, כנרת ועמקים"),
        ("תצפית הכותל המערבי", 31.776, 35.233, "ירושלים והרי יהודה"),
        ("הר קנאים", 31.299, 35.297, "ים המלח, מדבר יהודה והבקעה"),
        ("צוק שלו", 29.530, 34.892, "ערבה ואילת"),
        ("מצפה גבעת חייל", 30.973, 34.668, "הר הנגב"),
        ("הר הזבל הוד השרון", 32.133, 34.888, "שרון ומרכז"),
        ("מצפור אמיר מי־טל", 33.076, 35.195, "גולן וגליל עליון"),
        ("עין דילבה", 31.610, 35.146, "יהודה ושומרון"),
        # Near the Green Line, on the Israeli side.
        ("מצפה ספיר", 32.222, 34.984, "שרון ומרכז"),
        ("עין מלקוח", 32.408, 35.489, "גליל תחתון, כנרת ועמקים"),
        ("חניון שטיינר (יער יתיר)", 31.348, 35.085, "נגב צפוני"),
    ],
)
def test_known_spots(name, lat, lon, region):
    assert region_of(lat, lon) == region, name


def test_every_spot_has_a_region():
    spots = pd.read_csv("data/spots.csv")
    regions = {region_of(lat, lon) for lat, lon in zip(spots["lat"], spots["lon"])}
    # All 11 regions are in use, and each comes from the menu list.
    assert regions == set(REGIONS["display_order"])


def test_display_order_matches_the_shapes():
    shapes = {region["name"] for region in REGIONS["check_order"]}
    assert shapes == set(REGIONS["display_order"])
