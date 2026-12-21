"""Save pipeline results into the SQLite database, without creating duplicates.

Every table has a primary key, and every write is an "upsert": insert the row,
or if a row with the same key already exists, update it instead. So running
the pipeline twice in a row leaves the same number of rows.
"""

import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
DB_PATH = ROOT / "data" / "coffee.db"
SCHEMA = ROOT / "schema.sql"


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(exist_ok=True)
    connection = sqlite3.connect(path)
    connection.executescript(SCHEMA.read_text(encoding="utf-8"))
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def upsert(connection: sqlite3.Connection, table: str, rows: pd.DataFrame, key: list[str]) -> int:
    """Insert rows, or update the existing row when the key is already there."""
    columns = list(rows.columns)
    updates = [c for c in columns if c not in key]
    sql = (
        f"INSERT INTO {table} ({', '.join(columns)}) "
        f"VALUES ({', '.join('?' for _ in columns)}) "
        f"ON CONFLICT ({', '.join(key)}) DO UPDATE SET "
        + ", ".join(f"{c} = excluded.{c}" for c in updates)
    )
    # pandas uses NaN for empty cells; the database wants NULL (None in Python).
    values = rows.astype(object).where(rows.notna(), None).itertuples(index=False, name=None)
    connection.executemany(sql, values)
    return len(rows)


def save(connection: sqlite3.Connection, cells, spots, forecasts, scores, now: str) -> dict[str, int]:
    """Write one pipeline run. All four tables are saved together or not at all.

    The app only looks ahead, so hours before `now` ('YYYY-MM-DD HH:00:00') are
    deleted first: the database keeps the coming days and nothing older.
    """
    with connection:  # one transaction: if anything fails, nothing is saved
        for table in ["hourly_scores", "forecasts"]:
            connection.execute(f"DELETE FROM {table} WHERE time < ?", (now,))
        return {
            "cells": upsert(connection, "cells", cells, ["cell"]),
            "spots": upsert(connection, "spots", spots, ["osm_id"]),
            "forecasts": upsert(connection, "forecasts", forecasts, ["cell", "time"]),
            "hourly_scores": upsert(connection, "hourly_scores", scores, ["osm_id", "time"]),
        }


def row_counts(connection: sqlite3.Connection) -> dict[str, int]:
    tables = ["cells", "spots", "forecasts", "hourly_scores"]
    return {t: connection.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
