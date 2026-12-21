"""The coffee pipeline: download, score and save, in one run.

  1. Extract:   read the spots (data/spots.csv, refreshed by fetch_spots.py)
                and download the hourly forecast for every cell from Open-Meteo.
  2. Transform: compute the coffee score and comfort for every spot and coffee hour.
  3. Load:      upsert everything into data/coffee.db (SQLite).

Run it as often as you like: rows are updated in place, never duplicated,
and hours that have already passed are deleted. The database keeps no history.
"""

import sys
from pathlib import Path

import pandas as pd

import db
from fetch_forecasts import assign_cells, fetch_cell_forecasts, score_hours

SPOTS_CSV = Path(__file__).parent / "data" / "spots.csv"
SPOT_COLUMNS = ["osm_id", "kind", "name", "region", "cell", "lat", "lon", "description", "image_url", "wikidata", "shade"]


def as_text_time(frame: pd.DataFrame) -> pd.DataFrame:
    """SQLite has no date type: store times as sortable text, 'YYYY-MM-DD HH:MM:SS'."""
    frame = frame.copy()
    frame["time"] = frame["time"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return frame


def run() -> None:
    # The app only looks ahead: hours before the current one are not kept.
    now = pd.Timestamp.now(tz="Asia/Jerusalem").tz_localize(None).floor("h")
    spots, cells = assign_cells(pd.read_csv(SPOTS_CSV))
    forecasts = fetch_cell_forecasts(cells)
    forecasts = forecasts[forecasts["time"] >= now]
    scores = score_hours(spots, forecasts)

    forecasts = as_text_time(forecasts)
    # Israel time, also on GitHub's servers (which run on UTC).
    forecasts["fetched_at"] = pd.Timestamp.now(tz="Asia/Jerusalem").strftime("%Y-%m-%d %H:%M:%S")

    connection = db.connect()
    before = db.row_counts(connection)
    written = db.save(
        connection, cells, spots[SPOT_COLUMNS], forecasts, as_text_time(scores),
        now=now.strftime("%Y-%m-%d %H:%M:%S"),
    )
    after = db.row_counts(connection)
    connection.close()

    print(f"Keeping hours from {now} on\n")
    print(f"{'table':<14} {'written':>8} {'before':>8} {'after':>8} {'change':>7}")
    for table in after:
        change = after[table] - before[table]
        print(f"{table:<14} {written[table]:>8} {before[table]:>8} {after[table]:>8} {change:>+7}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run()
