"""Download coffee spots in Israel from OpenStreetMap and save them as a table.

Spots: named springs, viewpoints and picnic sites, and whether each one is shaded.
Source: OpenStreetMap via the Overpass API. Data (c) OpenStreetMap contributors, ODbL.
Output: data/spots.csv
"""

import time
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests

# Public Overpass servers. The main one is often busy, so we fall back to mirrors.
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
ATTEMPTS_PER_SERVER = 2
OUTPUT = Path(__file__).parent / "data" / "spots.csv"
HEBREW_FIXES = Path(__file__).parent / "data" / "hebrew_names.csv"
HEBREW_LETTER = "[\u0590-\u05FF]"

# Overpass query: every named spring, viewpoint and picnic site in Israel and in Judea and
# Samaria. OpenStreetMap's "IL" area leaves Judea and Samaria out; they sit in its "PS" area,
# together with Gaza.
# "out tags center" returns each place's tags plus one point (the centre for areas).
# In the PS area only a box east of 34.85 E is taken: all of Judea and Samaria, none of Gaza.
JUDEA_SAMARIA_BOX = "31.30,34.85,32.60,35.60"  # south, west, north, east
# The spots, as an Overpass set named .spots that the shade queries below reuse.
SPOTS = f"""
area["ISO3166-1"="IL"][admin_level=2]->.il;
area["ISO3166-1"="PS"]->.ps;
(
  nwr["natural"="spring"]["name"](area.il);
  nwr["tourism"="viewpoint"]["name"](area.il);
  nwr["tourism"="picnic_site"]["name"](area.il);
  nwr["natural"="spring"]["name"](area.ps)({JUDEA_SAMARIA_BOX});
  nwr["tourism"="viewpoint"]["name"](area.ps)({JUDEA_SAMARIA_BOX});
  nwr["tourism"="picnic_site"]["name"](area.ps)({JUDEA_SAMARIA_BOX});
)->.spots;
"""
QUERY = f"[out:json][timeout:120];{SPOTS}.spots out tags center;"

# Shade. OpenStreetMap has no "shaded" tag for a spot, so we infer it from what is mapped
# around it. Each query returns the ids of the spots that pass; the first that matches names
# the shade. (around.X:30 = within 30 metres of anything in set X.)
WOODS = """(way["landuse"="forest"]{near};relation["landuse"="forest"]{near};
            way["natural"="wood"]{near};relation["natural"="wood"]{near};)"""
SHADE_QUERIES = {
    # Inside a forest or wood: map_to_area turns the woods into areas we can look inside.
    "forest": WOODS.format(near="(around.spots:300)") + "->.woods; .woods map_to_area->.wood_areas; nwr.spots(area.wood_areas);",
    # At the edge of one.
    "forest_edge": WOODS.format(near="(around.spots:30)") + "->.woods; nwr.spots(around.woods:30);",
    # Next to a single mapped tree, or a shelter (a roof over the tables).
    "tree": 'node["natural"="tree"](around.spots:25)->.trees; nwr.spots(around.trees:25);',
    "shelter": 'nwr["amenity"="shelter"](around.spots:30)->.shelters; nwr.spots(around.shelters:30);',
}
# The spot's own description says it is shaded. Whole words only: "צל" alone would also
# match words like "אצל" or "מצלמה".
SHADE_WORDS = r"(?:^|[^\u0590-\u05FF])(?:צל|מוצל|מוצלת|מוצלים|בצל|הצל|צילו)(?:$|[^\u0590-\u05FF])|\bshad(?:e|ed|y)\b"

# "No shade", "without a shaded place", "there is no shade".
NO_SHADE_WORDS = r"(?:ללא|בלי|אין)\s+(?:מקום\s+|פינה\s+)?(?:צל|מוצל)"


def fetch_elements(query: str = QUERY, allow_empty: bool = False) -> list[dict]:
    """Run a query, trying each server in turn until one answers."""
    errors = []
    for url in OVERPASS_URLS:
        for attempt in range(1, ATTEMPTS_PER_SERVER + 1):
            try:
                response = requests.post(
                    url,
                    data={"data": query},
                    headers={"User-Agent": "coffee-corners (open-source learning project)"},
                    timeout=330,
                )
                response.raise_for_status()
                # A busy or broken server can answer "200 OK" with an error page or no elements.
                answer = response.json()
                if "elements" not in answer or (not answer["elements"] and not allow_empty):
                    raise ValueError(answer.get("remark", "no elements"))
                print(f"Fetched {len(answer['elements'])} elements from {url}")
                return answer["elements"]
            except (requests.RequestException, ValueError) as error:
                print(f"{url} attempt {attempt} failed: {type(error).__name__}")
                errors.append(error)
                time.sleep(5 * attempt)
    raise RuntimeError(f"All Overpass servers failed: {errors[-1]}")


def kind_of(tags: dict) -> str:
    if tags.get("natural") == "spring":
        return "spring"
    if tags.get("tourism") == "viewpoint":
        return "viewpoint"
    return "picnic_site"


def image_url(tags: dict) -> str | None:
    """A photo for the spot card: a direct image link, or a Wikimedia Commons file."""
    if tags.get("image", "").startswith("http"):
        return tags["image"]
    commons = tags.get("wikimedia_commons", "")
    if commons.startswith("File:"):
        return "https://commons.wikimedia.org/wiki/Special:FilePath/" + quote(commons[5:]) + "?width=600"
    return None


def to_row(element: dict) -> dict:
    tags = element.get("tags", {})
    # Nodes carry lat/lon directly; ways and relations carry a "center".
    point = element if "lat" in element else element.get("center", {})
    return {
        "osm_id": f"{element['type']}/{element['id']}",
        "kind": kind_of(tags),
        "name": tags.get("name:he") or tags.get("name"),
        "lat": point.get("lat"),
        "lon": point.get("lon"),
        "description": tags.get("description:he") or tags.get("description"),
        "image_url": image_url(tags),
        "wikidata": tags.get("wikidata"),
    }


def apply_hebrew_fixes(spots: pd.DataFrame) -> pd.DataFrame:
    """Hebrew for the few spots that OpenStreetMap names or describes in another language.

    data/hebrew_names.csv holds translations by osm_id: an empty cell keeps the original,
    and "-" removes it (a name of "-" means the spot has no real name). Spots still
    without a Hebrew name after that are dropped: the app speaks Hebrew.
    """
    fixes = pd.read_csv(HEBREW_FIXES, dtype=str).set_index("osm_id")
    spots = spots.set_index("osm_id")
    for column in ["name", "description"]:
        new = fixes[column].dropna().reindex(spots.index).dropna()
        spots.loc[new.index, column] = new.replace("-", None)
    spots = spots.reset_index()
    return spots[spots["name"].fillna("").str.contains(HEBREW_LETTER)]


def shade_sources() -> dict[str, set[str]]:
    """For each shade rule, the osm_ids of the spots that pass it."""
    found = {}
    for source, body in SHADE_QUERIES.items():
        elements = fetch_elements(f"[out:json][timeout:300];{SPOTS}{body}out ids;", allow_empty=True)
        found[source] = {f"{e['type']}/{e['id']}" for e in elements}
        print(f"  shade from {source}: {len(found[source])} spots")
    return found


def add_shade(spots: pd.DataFrame, sources: dict[str, set[str]]) -> pd.DataFrame:
    """A "shade" column: why the spot counts as shaded (forest, forest_edge, tree, shelter,
    description), or empty when nothing suggests shade."""
    spots = spots.copy()
    description = spots["description"].fillna("")
    no_shade = description.str.contains(NO_SHADE_WORDS, regex=True)
    described = description.str.contains(SHADE_WORDS, case=False, regex=True) & ~no_shade
    sources = {**sources, "description": set(spots.loc[described, "osm_id"])}
    spots["shade"] = [next((s for s, ids in sources.items() if osm_id in ids), None) for osm_id in spots["osm_id"]]
    # Someone who was there and wrote "no shade" beats any guess from the map.
    spots.loc[no_shade, "shade"] = None
    return spots


def build_table(elements: list[dict]) -> pd.DataFrame:
    spots = pd.DataFrame([to_row(e) for e in elements])
    # Drop rows with no location, and repeat entries for the same place.
    spots = spots.dropna(subset=["lat", "lon"])
    spots = spots.drop_duplicates(subset=["osm_id"])
    spots = apply_hebrew_fixes(spots)
    spots["lat"] = spots["lat"].round(6)
    spots["lon"] = spots["lon"].round(6)
    return spots.sort_values(["kind", "name"]).reset_index(drop=True)


def summarize(spots: pd.DataFrame) -> pd.DataFrame:
    """Per kind: how many spots, and how many have a description, a photo or shade."""
    return spots.groupby("kind").agg(
        spots=("osm_id", "count"),
        with_description=("description", "count"),
        with_photo=("image_url", "count"),
        shaded=("shade", "count"),
    )


if __name__ == "__main__":
    spots = add_shade(build_table(fetch_elements()), shade_sources())
    OUTPUT.parent.mkdir(exist_ok=True)
    # utf-8-sig so Hebrew shows correctly when the CSV is opened in Excel.
    spots.to_csv(OUTPUT, index=False, encoding="utf-8-sig")
    print(f"Saved {len(spots)} spots to {OUTPUT.relative_to(Path(__file__).parent)}\n")
    print(summarize(spots).to_string())
