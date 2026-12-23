# Coffee Corners
**Where in Israel is it nicest to brew coffee outdoors, and when?**

A map of 1,370 springs, viewpoints and picnic sites across Israel. Each spot gets an hourly
"coffee score" from 0 to 10 for the coming week, based on the weather forecast. The site
updates itself four times a day.

**Live site: [adilevy2911-droid.github.io/coffee-corners](https://adilevy2911-droid.github.io/coffee-corners/)** (in Hebrew)

Pick a day and a region (or "near me"), and the site lists the ten best spots, each with its best
hour. Open a spot to see the weather and a bar for every hour from 07:00 to 17:00. Hover over an
hour to see how its score was built.

## How it works

```mermaid
flowchart LR
    OSM[OpenStreetMap<br/>springs, viewpoints,<br/>picnic sites] --> SPOTS[fetch_spots.py<br/>data/spots.csv]
    SPOTS --> PIPE
    METEO[Open-Meteo<br/>hourly forecast,<br/>7 days] --> PIPE[pipeline.py<br/>pandas + score.py]
    PIPE --> DB[(SQLite<br/>coffee.db)]
    DB --> SQL[analysis.sql<br/>insights]
    DB --> EXPORT[export.py<br/>JSON]
    EXPORT --> SITE[Leaflet map<br/>GitHub Pages]
    GHA{{GitHub Actions<br/>4 times a day}} -.runs.-> PIPE
```

1. **Extract.** `fetch_spots.py` downloads named springs, viewpoints and picnic sites from
   OpenStreetMap through the Overpass API. It keeps only spots with a Hebrew name; a short list
   of translations (`data/hebrew_names.csv`) fills in the rest. It also works out which spots are
   shaded (see below). Spots rarely change, so this runs by hand and the result is committed. `pipeline.py` then groups nearby spots into cells of
   about 10 km and asks Open-Meteo for each cell's hourly forecast: 210 cells instead of
   1,370 spots, in a few batched requests.
2. **Transform.** `score.py` scores every spot for every coffee hour (07:00–17:00), and each
   spot gets one of 11 regions by a point-in-polygon test against hand-drawn borders
   (`data/regions.json`).
3. **Load.** Everything is upserted into SQLite: four normalized tables, and a `daily_ranking`
   view that ranks each day's spots with window functions. The app keeps no history: hours that
   have passed are deleted on every run, so the database stays about 13 MB.
4. **Publish.** `export.py` writes three small JSON files, and GitHub Actions publishes them with
   the static site to GitHub Pages. Nothing generated is committed to the repository.

## The coffee score

The score is **relative to the season**: what makes coffee outside pleasant in winter (sun, no
wind, the warm midday hours) is the opposite of summer (shade, a breeze, early or late hours).
A 10 means "as good as it gets this time of year".

| Step | Points |
|---|---|
| A dry hour starts from | 6 |
| Seasonal bonuses: four checks in summer and winter, two in spring and autumn | up to +4 |
| Strong wind, 20–29 km/h | −2 |
| Stormy wind, 30 km/h or more | −4 |
| Cold: under 10 °C (under 8 °C in winter) | −2 |
| Very hot: over 32 °C | −2 |
| Chance of rain over 20% | scales the whole score down, to 0 at 100% |

**Shade.** OpenStreetMap has no "shaded" tag, so `fetch_spots.py` infers it from what is mapped
around each spot: inside a forest or wood, within 30 m of one, next to a mapped tree or a shelter,
or a description that says so ("מוצל", "בצל העצים"). A description that says "no shade" wins over
the map. 508 of the 1,370 spots come out shaded, among them two thirds of the picnic sites. Shade
earns the summer bonus and costs the winter "sun on you" bonus, so in July a forest picnic site
beats an open viewpoint, and in January it's the other way round.

Among spots with the same score, the one whose weather is closest to the season's ideal ranks
first.

The first version had no penalties: every dry hour started at 7 and could only go up. In practice
96% of all hours scored 8 or more, including every hour with a 30 km/h wind. The penalties
fixed that: an hour with strong wind or cold can no longer reach 8.

## What the data says

From the week of 22–27 December 2026. The forecast changes, so `analysis.py` gives
today's version.

- **In winter, the best coffee is at 2 p.m.** At 14:00 half of the spots reach a 10. Between
  07:00 and 10:00 none do, and the average is about 7.
- **On a weaker day, head south.** On 23 and 24 December the Dead Sea and the Arava ranked first
  and second, while no spot in Haifa and the Carmel reached a 10. On sunny days the regions
  are almost even.
- **In winter, skip the picnic site.** Viewpoints reach a 10 on 39% of spot-days, picnic sites
  on only 16%. Most picnic sites sit in shaded forests, and in winter you want the sun. In summer
  this should flip.

## Run it yourself

Python 3.11 or later.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows; on macOS or Linux: source .venv/bin/activate
pip install -r requirements.txt

python pipeline.py              # download the forecast, score it, save to data/coffee.db
python export.py                # write the JSON files into site/data/
python -m http.server 8765 --directory site     # open http://localhost:8765

python analysis.py              # the SQL analysis
python fetch_spots.py           # refresh the spot list from OpenStreetMap (optional)
```

Tests:

```bash
pip install pytest
python -m pytest
```

The tests check the score rules (for example, no windy hour ever reaches 8), that known spots
land in the right region, and how shade is read from descriptions. GitHub Actions runs them before every update, so a broken score never
reaches the site.

## Files

| File | What it does |
|---|---|
| `fetch_spots.py` | Downloads the spots from OpenStreetMap into `data/spots.csv` |
| `fetch_forecasts.py` | Regions, forecast cells, the Open-Meteo download and hourly scoring |
| `score.py` | The coffee score and the reasons behind it |
| `pipeline.py` | Runs extract, transform and load in one go |
| `schema.sql`, `db.py` | The SQLite tables, the ranking view, and upserts in one transaction |
| `analysis.sql`, `analysis.py` | Six questions about the coming week, answered in SQL |
| `export.py` | Turns the database into JSON for the website |
| `site/` | The map: plain HTML, CSS and JavaScript with Leaflet |
| `.github/workflows/update-forecast.yml` | Tests, pipeline and deployment, four times a day |
| `tests/` | pytest tests for the score, the regions, the shade rules and the forecast retries |

## Built with

Python, pandas, SQLite, SQL (CTEs, window functions, upserts), pytest, Leaflet, GitHub Actions,
GitHub Pages. Everything runs on free services with no API keys.

## Limitations

- **Shade is inferred, not measured.** A spot inside a mapped forest may sit in a sunny
  clearing, and a spot under an unmapped tree counts as open.
- **One forecast per 10 km cell.** Spots in the same cell share one forecast, which can miss
  differences between a valley and the ridge above it.
- **Region borders are approximate.** They were drawn by hand. The Judea and Samaria border
  was checked against OpenStreetMap's own areas.
- **Spots are only as good as OpenStreetMap.** Some are missing, and some names or photos are
  wrong.

## Data and credits

- Spots: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, under the ODbL.
- Weather: [Open-Meteo](https://open-meteo.com/), under CC BY 4.0.
- Photos: [Wikimedia Commons](https://commons.wikimedia.org/). Each photo's author and
  licence are shown next to it on the site.
- Map tiles: OpenStreetMap.
