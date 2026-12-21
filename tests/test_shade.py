"""Tests for how fetch_spots.py decides that a spot is shaded (no network needed)."""

import pandas as pd

from fetch_spots import add_shade


def shade_of(descriptions, sources=None):
    spots = pd.DataFrame({"osm_id": [f"node/{i}" for i in range(len(descriptions))], "description": descriptions})
    shade = add_shade(spots, sources or {})["shade"]
    return [value if pd.notna(value) else None for value in shade]  # pandas keeps "empty" as NaN


def test_description_says_shaded():
    assert shade_of(["שולחנות פיקניק תחת צל עצי זית", "חניון מוצל ויפהפה", "Nice shaded spot"]) == [
        "description", "description", "description"
    ]


def test_words_that_only_contain_the_letters_of_shade():
    # "אצל" and "מצלמה" contain צל, but say nothing about shade.
    assert shade_of(["ליד הבית אצל סבתא", "מקום טוב למצלמה"]) == [None, None]


def test_no_shade_beats_the_map():
    # Someone who was there wrote "no shade": that wins even if the spot is inside a forest.
    assert shade_of(["בריכה בנחל, מקום נחמד ללא צל"], {"forest": {"node/0"}}) == [None]


def test_map_rules_in_order():
    sources = {"forest": {"node/0"}, "forest_edge": {"node/0", "node/1"}, "tree": {"node/2"}, "shelter": set()}
    assert shade_of(["", "", "", ""], sources) == ["forest", "forest_edge", "tree", None]
