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
import sys
from pathlib import Path

import pandas as pd

import db

SITE_DATA = Path(__file__).parent / "site" / "data"
ATTRIBUTION = "Map data © OpenStreetMap contributors (ODbL). Weather data by Open-Meteo.com (CC BY 4.0)."


def write_json(name: str, content: dict) -> int:
    path = SITE_DATA / name
    # Compact: no spaces, and Hebrew written as letters rather than \u escapes.
    path.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return path.stat().st_size


def spots_geojson(connection) -> dict:
    spots = pd.read_sql("SELECT * FROM spots ORDER BY osm_id", connection)
    features = []
    for spot in spots.to_dict("records"):
        lon, lat = spot.pop("lon"), spot.pop("lat")
        properties = {key: value for key, value in spot.items() if pd.notna(value)}
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": properties,
        })
    return {"type": "FeatureCollection", "attribution": ATTRIBUTION, "features": features}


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
    # Every spot in a cell has the same weather and score, so take one spot per cell.
    rows = pd.read_sql(
        """
        SELECT f.cell, f.time, f.temperature_c, f.wind_kmh, f.rain_chance_pct, f.cloud_cover_pct, h.score
        FROM forecasts AS f
        JOIN (SELECT cell, MIN(osm_id) AS osm_id FROM spots GROUP BY cell) AS one USING (cell)
        JOIN hourly_scores AS h ON h.osm_id = one.osm_id AND h.time = f.time
        ORDER BY f.cell, f.time
        """,
        connection,
    )
    columns = ["time", "temperature_c", "wind_kmh", "rain_chance_pct", "cloud_cover_pct", "score"]
    return {
        "generated_at": generated_at,
        "columns": columns,
        "cells": {cell: group[columns].values.tolist() for cell, group in rows.groupby("cell")},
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
