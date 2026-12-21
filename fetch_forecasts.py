"""Download the weather forecast for every coffee spot and score each hour.

Nearby spots share one forecast: spots are grouped into cells of about 10 km,
and Open-Meteo is asked once per cell. Source: Open-Meteo (free, non-commercial).
Input:  data/spots.csv (from fetch_spots.py)
Output: data/forecast_scores.csv, one row per spot per hour (not committed to Git)
"""

import sys
from pathlib import Path

import pandas as pd
import requests

from score import coffee_score, weather_comfort

DATA = Path(__file__).parent / "data"
SPOTS = DATA / "spots.csv"
OUTPUT = DATA / "forecast_scores.csv"
RANKING = DATA / "daily_ranking.csv"

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = ["temperature_2m", "wind_speed_10m", "precipitation_probability", "cloud_cover"]
FORECAST_DAYS = 3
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
    """One row per cell per hour, with the weather columns the score needs."""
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
    forecasts = pd.concat(frames, ignore_index=True)
    forecasts["time"] = pd.to_datetime(forecasts["time"])
    return forecasts


def score_spots(spots: pd.DataFrame, forecasts: pd.DataFrame) -> pd.DataFrame:
    """Join every spot to its cell's hourly forecast and compute the coffee score."""
    rows = spots[["osm_id", "kind", "name", "region", "cell"]].merge(forecasts, on="cell")
    rows = rows.dropna(subset=HOURLY)
    # Keep only hours worth going out for: daylight, and not already past.
    now = pd.Timestamp.now(tz="Asia/Jerusalem").tz_localize(None).floor("h")
    rows = rows[rows["time"].dt.hour.between(FIRST_HOUR, LAST_HOUR) & (rows["time"] >= now)]
    rows["score"] = [
        coffee_score(
            when=time,
            temp_c=temp,
            wind_kmh=wind,
            rain_chance_pct=rain,
            cloud_cover_pct=cloud,
            # OpenStreetMap does not say whether a spot is shaded; assume open for now.
            shaded=False,
        )
        for time, temp, wind, rain, cloud in zip(
            rows["time"],
            rows["temperature_2m"],
            rows["wind_speed_10m"],
            rows["precipitation_probability"],
            rows["cloud_cover"],
        )
    ]
    rows["comfort"] = [
        weather_comfort(time, temp, wind, cloud)
        for time, temp, wind, cloud in zip(
            rows["time"], rows["temperature_2m"], rows["wind_speed_10m"], rows["cloud_cover"]
        )
    ]
    return rows.drop(columns=["cell"])


def region_of(lat: float) -> str:
    for southern_edge, name in REGIONS:
        if lat >= southern_edge:
            return name
    return REGIONS[-1][1]


def rank_daily(scores: pd.DataFrame) -> pd.DataFrame:
    """Rank spots against each other, day by day, in the whole country and per region.

    The coffee score is generous: on a nice day most spots reach 10 at some hour.
    Order: best hour's score, then how close that hour's weather is to the
    season's ideal (comfort), then the average score across the day.
    """
    scores = scores.assign(date=scores["time"].dt.date)
    # Each spot's best hour: highest score, and among equal scores the most comfortable.
    best = (
        scores.sort_values(["score", "comfort"], ascending=False)
        .groupby(["osm_id", "date"], as_index=False)
        .first()
    )
    best = best[["osm_id", "date", "name", "kind", "region", "time", "score", "comfort"]].rename(
        columns={"time": "best_hour", "score": "best_score"}
    )
    day_avg = scores.groupby(["osm_id", "date"], as_index=False)["score"].mean()
    daily = best.merge(day_avg.rename(columns={"score": "day_avg"}), on=["osm_id", "date"])
    daily["day_avg"] = daily["day_avg"].round(2)
    daily = daily.sort_values(
        ["date", "best_score", "comfort", "day_avg"], ascending=[True, False, False, False]
    )
    daily["rank"] = daily.groupby("date").cumcount() + 1
    daily["rank_in_region"] = daily.groupby(["date", "region"]).cumcount() + 1
    return daily.reset_index(drop=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    spots, cells = assign_cells(pd.read_csv(SPOTS))
    print(f"{len(spots)} spots grouped into {len(cells)} forecast cells")

    forecasts = fetch_cell_forecasts(cells)
    scores = score_spots(spots, forecasts)
    scores.to_csv(OUTPUT, index=False, encoding="utf-8-sig")
    size_mb = OUTPUT.stat().st_size / 1_000_000
    print(f"Saved {len(scores):,} spot-hours to {OUTPUT.name} ({size_mb:.1f} MB)")
    print(f"Hours covered: {scores['time'].min()} to {scores['time'].max()}\n")

    daily = rank_daily(scores)
    daily.to_csv(RANKING, index=False, encoding="utf-8-sig")
    print(f"Saved daily ranking to {RANKING.name}\n")

    first_day = daily[daily["date"] == daily["date"].min()]
    distinct = first_day[["best_score", "comfort", "day_avg"]].drop_duplicates()
    print(f"{first_day['date'].iloc[0]}: {len(first_day)} spots, "
          f"{(first_day['best_score'] == 10).sum()} reach 10 at their best hour, "
          f"{len(distinct)} distinct (score, comfort, average) combinations to rank by\n")
    print("Spots per region:")
    print(first_day["region"].value_counts().to_string(), "\n")
    columns = ["rank_in_region", "rank", "name", "kind", "best_hour", "best_score", "comfort", "day_avg"]
    for _, region in REGIONS:
        print(f"Top 3 in {region}:")
        print(first_day[first_day["region"] == region].head(3)[columns].to_string(index=False), "\n")
