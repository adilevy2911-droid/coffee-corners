"""Export the database into small JSON files for the website (site/data/).

  spots.geojson  every spot as a map point: name, kind, region, description, photo.
                 Changes only when the spot list changes.
  ranking.json   per day: each spot's best hour, score and ranks (from the daily_ranking view).
  hourly.json    per forecast cell: the weather and coffee score of every coffee hour.
                 The score depends only on the cell's weather, so one series serves all
                 the spots in that cell instead of repeating it for each spot.

Run after pipeline.py. GitHub Actions publishes site/ to GitHub Pages.
"""

import json
import re
import sys
from pathlib import Path

import pandas as pd

import db
from fetch_forecasts import REGIONS
from score import score_reasons

SITE_DATA = Path(__file__).parent / "site" / "data"
ATTRIBUTION = "Map data © OpenStreetMap contributors (ODbL). Weather data by Open-Meteo.com (CC BY 4.0)."


def write_json(name: str, content: dict) -> int:
    path = SITE_DATA / name
    # Compact: no spaces, and Hebrew written as letters rather than \u escapes.
    path.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return path.stat().st_size


COMMONS_FILE_URL = "https://commons.wikimedia.org/wiki/Special:FilePath/{}?width=600"
# A direct Commons link: .../wikipedia/commons/a/ab/Name.jpg, or a thumbnail of it:
# .../wikipedia/commons/thumb/a/ab/Name.jpg/600px-Name.jpg
COMMONS_UPLOAD = re.compile(r"upload\.wikimedia\.org/wikipedia/commons/(?:thumb/)?\w/\w\w/([^/?#]+)")


def commons_photo(url: str | None) -> str | None:
    """A 600 px Commons photo, or None.

    Only Wikimedia Commons photos are shown: their author and licence are known, so the
    site can credit them. Photos from other sites have no known licence and are dropped.
    """
    if not isinstance(url, str):
        return None
    if "commons.wikimedia.org/wiki/Special:FilePath/" in url:
        return url
    match = COMMONS_UPLOAD.search(url)
    return COMMONS_FILE_URL.format(match.group(1)) if match else None


def spots_geojson(connection) -> dict:
    spots = pd.read_sql("SELECT * FROM spots ORDER BY osm_id", connection)
    spots["image_url"] = spots["image_url"].map(commons_photo)
    features = []
    for spot in spots.to_dict("records"):
        lon, lat = spot.pop("lon"), spot.pop("lat")
        properties = {key: value for key, value in spot.items() if pd.notna(value)}
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": properties,
        })
    # Region names north to south, for the website's menu.
    regions = [name for name in REGIONS["display_order"] if name in set(spots["region"])]
    return {"type": "FeatureCollection", "attribution": ATTRIBUTION, "regions": regions, "features": features}


def ranking(connection, generated_at: str) -> dict:
    rows = pd.read_sql(
        "SELECT day, osm_id, substr(best_hour, 12, 2) + 0 AS best_hour, best_score, "
        "rank, rank_in_region FROM daily_ranking ORDER BY day, rank",
        connection,
    )
    columns = ["osm_id", "best_hour", "best_score", "rank", "rank_in_region"]
    return {
        "generated_at": generated_at,
        "columns": columns,
        # A list of rows per day is much smaller than a list of {key: value} objects.
        "days": {day: group[columns].values.tolist() for day, group in rows.groupby("day")},
    }


def hourly(connection, generated_at: str) -> dict:
    # Spots in a cell share the weather, and the score depends only on the weather and on
    # shade. So one series per cell for open spots, and one more ("<cell>s") for shaded ones.
    rows = pd.read_sql(
        """
        SELECT f.cell || CASE WHEN one.shaded THEN 's' ELSE '' END AS series,
               one.shaded, f.time, f.temperature_c, f.wind_kmh, f.rain_chance_pct, f.cloud_cover_pct, h.score
        FROM forecasts AS f
        JOIN (SELECT cell, shade IS NOT NULL AS shaded, MIN(osm_id) AS osm_id
              FROM spots GROUP BY cell, shaded) AS one USING (cell)
        JOIN hourly_scores AS h ON h.osm_id = one.osm_id AND h.time = f.time
        ORDER BY series, f.time
        """,
        connection,
    )
    # Why each hour got its score, as a short code the website turns into words (score.py).
    rows["why"] = [
        score_reasons(pd.Timestamp(time), temp, wind, cloud, bool(shaded))
        for time, temp, wind, cloud, shaded in zip(
            rows["time"], rows["temperature_c"], rows["wind_kmh"], rows["cloud_cover_pct"], rows["shaded"]
        )
    ]
    columns = ["time", "temperature_c", "wind_kmh", "rain_chance_pct", "cloud_cover_pct", "score", "why"]
    return {
        "generated_at": generated_at,
        "columns": columns,
        "cells": {series: group[columns].values.tolist() for series, group in rows.groupby("series")},
    }


def run() -> None:
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    generated_at = pd.Timestamp.now(tz="Asia/Jerusalem").strftime("%Y-%m-%d %H:%M")
    connection = db.connect()
    sizes = {
        "spots.geojson": write_json("spots.geojson", spots_geojson(connection)),
        "ranking.json": write_json("ranking.json", ranking(connection, generated_at)),
        "hourly.json": write_json("hourly.json", hourly(connection, generated_at)),
    }
    connection.close()
    for name, size in sizes.items():
        print(f"{name:<14} {size / 1000:>7.0f} KB")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run()
