"""Weather forecasts for the coffee spots, and the coffee score for each hour.

Nearby spots share one forecast: spots are grouped into cells of about 10 km,
and Open-Meteo is asked once per cell. Source: Open-Meteo (free, non-commercial).
Used by pipeline.py.
"""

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
# Coffee hours: from 07:00 to the 17:00 slot (sunset in winter is around 16:45).
FIRST_HOUR = 7
LAST_HOUR = 17

# Broad regions by latitude, north to south: (southern edge, name).
# A rough split for "best spots in my area"; the website can sort by real distance later.
REGIONS = [
    (32.6, "צפון"),
    (31.6, "מרכז"),
    (30.6, "דרום"),
    (-90.0, "אילת והערבה"),
]


def region_of(lat: float) -> str:
    for southern_edge, name in REGIONS:
        if lat >= southern_edge:
            return name
    return REGIONS[-1][1]


def assign_cells(spots: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Give every spot a region and a cell id; return the spots and one centre point per cell."""
    spots = spots.copy()
    spots["region"] = spots["lat"].map(region_of)
    spots["cell"] = (
        (spots["lat"] / CELL_DEGREES).round().astype(int).astype(str)
        + "_"
        + (spots["lon"] / CELL_DEGREES).round().astype(int).astype(str)
    )
    cells = spots.groupby("cell", as_index=False)[["lat", "lon"]].mean().round(4)
    return spots, cells


def fetch_cell_forecasts(cells: pd.DataFrame) -> pd.DataFrame:
    """One row per cell per hour: cell, time and the four weather columns."""
    frames = []
    for start in range(0, len(cells), BATCH_SIZE):
        batch = cells.iloc[start : start + BATCH_SIZE]
        response = requests.get(
            OPEN_METEO_URL,
            params={
                "latitude": ",".join(map(str, batch["lat"])),
                "longitude": ",".join(map(str, batch["lon"])),
                "hourly": ",".join(HOURLY),
                "wind_speed_unit": "kmh",
                "timezone": "Asia/Jerusalem",
                "forecast_days": FORECAST_DAYS,
            },
            timeout=60,
        )
        response.raise_for_status()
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
    rows = spots[["osm_id", "cell"]].merge(forecasts, on="cell")
    # Keep only hours worth going out for: daylight, and not already past.
    now = pd.Timestamp.now(tz="Asia/Jerusalem").tz_localize(None).floor("h")
    rows = rows[rows["time"].dt.hour.between(FIRST_HOUR, LAST_HOUR) & (rows["time"] >= now)]
    weather = list(
        zip(rows["time"], rows["temperature_c"], rows["wind_kmh"], rows["rain_chance_pct"], rows["cloud_cover_pct"])
    )
    rows = rows[["osm_id", "time"]].copy()
    rows["score"] = [
        # OpenStreetMap does not say whether a spot is shaded; assume open for now.
        coffee_score(time, temp, wind, rain, cloud, shaded=False)
        for time, temp, wind, rain, cloud in weather
    ]
    rows["comfort"] = [weather_comfort(time, temp, wind, cloud) for time, temp, wind, _, cloud in weather]
    return rows
