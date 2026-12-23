"""Weather forecasts for the coffee spots, and the coffee score for each hour.

Nearby spots share one forecast: spots are grouped into cells of about 10 km,
and Open-Meteo is asked once per cell. Source: Open-Meteo (free, non-commercial).
Used by pipeline.py.
"""

import json
import time
from pathlib import Path

import pandas as pd
import requests

from score import coffee_score, weather_comfort

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
# A week ahead, so the coming weekend is always covered. Days 4 to 7 are less certain.
FORECAST_DAYS = 7
# Open-Meteo's names for the hourly values, and our names for them.
HOURLY = {
    "temperature_2m": "temperature_c",
    "wind_speed_10m": "wind_kmh",
    "precipitation_probability": "rain_chance_pct",
    "cloud_cover": "cloud_cover_pct",
}
# 0.1 degrees is about 11 km north-south and 9.5 km east-west in Israel.
CELL_DEGREES = 0.1
# Open-Meteo accepts many locations in one request; keep batches modest.
BATCH_SIZE = 100
# Open-Meteo sometimes times out for a moment: try a few times before giving up.
ATTEMPTS = 3
RETRY_SECONDS = 10
# Coffee hours: from 07:00 to the 17:00 slot (sunset in winter is around 16:45).
FIRST_HOUR = 7
LAST_HOUR = 17

# Eleven regions with hand-drawn borders (data/regions.json), for "best spots in my area".
REGIONS = json.loads((Path(__file__).parent / "data" / "regions.json").read_text(encoding="utf-8"))


def inside(lon: float, lat: float, shape: list[list[float]]) -> bool:
    """Is the point inside the polygon? Ray casting: draw a line from the point to the east
    and count how many polygon edges it crosses. An odd count means inside."""
    crossings = 0
    for (x1, y1), (x2, y2) in zip(shape, shape[1:] + shape[:1]):
        if (y1 > lat) != (y2 > lat):  # the edge spans the point's latitude
            x_at_lat = x1 + (lat - y1) * (x2 - x1) / (y2 - y1)
            if x_at_lat > lon:
                crossings += 1
    return crossings % 2 == 1


def region_of(lat: float, lon: float) -> str:
    for region in REGIONS["check_order"]:
        if inside(lon, lat, region["shape"]):
            return region["name"]
    raise ValueError(f"No region contains {lat}, {lon}: extend data/regions.json")


def assign_cells(spots: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Give every spot a region and a cell id; return the spots and one centre point per cell."""
    spots = spots.copy()
    spots["region"] = [region_of(lat, lon) for lat, lon in zip(spots["lat"], spots["lon"])]
    spots["cell"] = (
        (spots["lat"] / CELL_DEGREES).round().astype(int).astype(str)
        + "_"
        + (spots["lon"] / CELL_DEGREES).round().astype(int).astype(str)
    )
    cells = spots.groupby("cell", as_index=False)[["lat", "lon"]].mean().round(4)
    return spots, cells


def get_with_retries(params: dict) -> requests.Response:
    """Ask Open-Meteo, and try again after a timeout, a lost connection or a busy server.

    Any other error (such as a mistake in our request) is raised at once: retrying won't fix it.
    """
    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = requests.get(OPEN_METEO_URL, params=params, timeout=60)
            if response.status_code != 429 and response.status_code < 500:
                response.raise_for_status()
                return response
            problem = f"status {response.status_code}"
        except (requests.Timeout, requests.ConnectionError) as error:
            problem = type(error).__name__
        print(f"Open-Meteo attempt {attempt} of {ATTEMPTS} failed: {problem}")
        if attempt < ATTEMPTS:
            time.sleep(RETRY_SECONDS * attempt)
    raise RuntimeError(f"Open-Meteo did not answer after {ATTEMPTS} attempts ({problem})")


def fetch_cell_forecasts(cells: pd.DataFrame) -> pd.DataFrame:
    """One row per cell per hour: cell, time and the four weather columns."""
    frames = []
    for start in range(0, len(cells), BATCH_SIZE):
        batch = cells.iloc[start : start + BATCH_SIZE]
        response = get_with_retries(
            {
                "latitude": ",".join(map(str, batch["lat"])),
                "longitude": ",".join(map(str, batch["lon"])),
                "hourly": ",".join(HOURLY),
                "wind_speed_unit": "kmh",
                "timezone": "Asia/Jerusalem",
                "forecast_days": FORECAST_DAYS,
            }
        )
        results = response.json()
        # A single location comes back as one object, several as a list.
        if isinstance(results, dict):
            results = [results]
        for cell_id, result in zip(batch["cell"], results):
            hourly = pd.DataFrame(result["hourly"])
            hourly["cell"] = cell_id
            frames.append(hourly)
    forecasts = pd.concat(frames, ignore_index=True).rename(columns=HOURLY)
    forecasts["time"] = pd.to_datetime(forecasts["time"])
    return forecasts.dropna(subset=list(HOURLY.values()))[["cell", "time", *HOURLY.values()]]


def score_hours(spots: pd.DataFrame, forecasts: pd.DataFrame) -> pd.DataFrame:
    """Coffee score and comfort for every spot and coming coffee hour."""
    spots = spots.assign(shaded=spots["shade"].notna())
    rows = spots[["osm_id", "cell", "shaded"]].merge(forecasts, on="cell")
    # Keep only hours worth going out for: daylight, and not already past.
    now = pd.Timestamp.now(tz="Asia/Jerusalem").tz_localize(None).floor("h")
    rows = rows[rows["time"].dt.hour.between(FIRST_HOUR, LAST_HOUR) & (rows["time"] >= now)]
    weather = list(
        zip(rows["time"], rows["temperature_c"], rows["wind_kmh"], rows["rain_chance_pct"], rows["cloud_cover_pct"])
    )
    shaded = rows["shaded"].tolist()
    rows = rows[["osm_id", "time"]].copy()
    rows["score"] = [
        coffee_score(time, temp, wind, rain, cloud, shade)
        for (time, temp, wind, rain, cloud), shade in zip(weather, shaded)
    ]
    rows["comfort"] = [weather_comfort(time, temp, wind, cloud) for time, temp, wind, _, cloud in weather]
    return rows
