"""Run every query in analysis.sql against the database and print the results.

Run pipeline.py first, so the database holds a fresh forecast.
"""

import re
import sys
from pathlib import Path

import pandas as pd

import db

QUERIES = Path(__file__).parent / "analysis.sql"
TITLE_MARK = "-- ## "


def load_queries(path: Path = QUERIES) -> list[tuple[str, str]]:
    """Split analysis.sql into (title, sql) pairs at every '-- ## title' line."""
    queries = []
    # Split only where a line starts with the mark, not where a comment mentions it.
    blocks = re.split(f"^{re.escape(TITLE_MARK)}", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    for block in blocks[1:]:
        title, _, sql = block.partition("\n")
        queries.append((title.strip(), sql.strip()))
    return queries


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    pd.set_option("display.width", 200)
    connection = db.connect()
    for title, sql in load_queries():
        result = pd.read_sql(sql, connection)
        print(f"=== {title} ===")
        print(result.to_string(index=False) if len(result) else "(no rows)", "\n")
    connection.close()
