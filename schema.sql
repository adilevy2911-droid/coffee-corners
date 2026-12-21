-- Coffee Corners database (SQLite).
-- Safe to run again and again: every statement only creates what is missing.

PRAGMA foreign_keys = ON;

-- Forecast cells: squares of about 10 km. Nearby spots share one forecast.
CREATE TABLE IF NOT EXISTS cells (
    cell TEXT PRIMARY KEY,          -- e.g. '328_352' = lat 32.8, lon 35.2
    lat  REAL NOT NULL,             -- centre of the spots in the cell
    lon  REAL NOT NULL
);

-- Coffee spots from OpenStreetMap: one row per spot.
CREATE TABLE IF NOT EXISTS spots (
    osm_id      TEXT PRIMARY KEY,   -- e.g. 'node/278477252'
    kind        TEXT NOT NULL CHECK (kind IN ('spring', 'viewpoint', 'picnic_site')),
    name        TEXT NOT NULL,
    region      TEXT NOT NULL,
    cell        TEXT NOT NULL REFERENCES cells (cell),
    lat         REAL NOT NULL,
    lon         REAL NOT NULL,
    description TEXT,
    image_url   TEXT,
    wikidata    TEXT,
    -- Why the spot counts as shaded (forest, forest_edge, tree, shelter, description),
    -- or NULL when nothing suggests shade. Inferred by fetch_spots.py.
    shade       TEXT
);

-- Hourly weather per cell, for the coming days only. A newer forecast for the same hour
-- replaces the older one, and hours that have passed are deleted on every run.
CREATE TABLE IF NOT EXISTS forecasts (
    cell            TEXT NOT NULL REFERENCES cells (cell),
    time            TEXT NOT NULL,  -- local time, 'YYYY-MM-DD HH:MM:SS'
    temperature_c   REAL NOT NULL,
    wind_kmh        REAL NOT NULL,
    rain_chance_pct REAL NOT NULL,
    cloud_cover_pct REAL NOT NULL,
    fetched_at      TEXT NOT NULL,  -- when this forecast was downloaded
    PRIMARY KEY (cell, time)
);

-- Coffee score per spot per coming coffee hour (07:00 to 17:00), computed in Python by score.py.
-- Past hours are deleted on every run, like forecasts.
CREATE TABLE IF NOT EXISTS hourly_scores (
    osm_id  TEXT NOT NULL REFERENCES spots (osm_id),
    time    TEXT NOT NULL,
    score   REAL NOT NULL,          -- coffee score, 0 to 10
    comfort REAL NOT NULL,          -- 0 to 1, only to break ties
    PRIMARY KEY (osm_id, time)
);

-- Daily ranking, in the whole country and per region.
-- Order: best hour's score, then that hour's comfort, then the day's average score.
DROP VIEW IF EXISTS daily_ranking;
CREATE VIEW daily_ranking AS
WITH hourly AS (
    -- Every scored hour, with the spot's details joined in.
    SELECT s.osm_id, s.name, s.kind, s.region,
           h.time, date(h.time) AS day, h.score, h.comfort
    FROM hourly_scores AS h
    JOIN spots AS s ON s.osm_id = h.osm_id
),
numbered AS (
    -- Number each spot's hours within a day, best first.
    SELECT *,
           ROW_NUMBER() OVER (
               PARTITION BY osm_id, day
               ORDER BY score DESC, comfort DESC, time
           ) AS hour_rank
    FROM hourly
),
day_average AS (
    SELECT osm_id, day, ROUND(AVG(score), 2) AS day_avg
    FROM hourly
    GROUP BY osm_id, day
)
SELECT n.day, n.region, n.osm_id, n.name, n.kind,
       n.time AS best_hour, n.score AS best_score, n.comfort, d.day_avg,
       ROW_NUMBER() OVER (
           PARTITION BY n.day
           ORDER BY n.score DESC, n.comfort DESC, d.day_avg DESC, n.osm_id
       ) AS rank,
       ROW_NUMBER() OVER (
           PARTITION BY n.day, n.region
           ORDER BY n.score DESC, n.comfort DESC, d.day_avg DESC, n.osm_id
       ) AS rank_in_region
FROM numbered AS n
JOIN day_average AS d ON d.osm_id = n.osm_id AND d.day = n.day
WHERE n.hour_rank = 1;
