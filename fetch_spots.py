"""Download coffee spots in Israel from OpenStreetMap and save them as a table.

Spots: named springs, viewpoints and picnic sites.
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
# together with Gaza, which build_table drops.
# "out tags center" returns each place's tags plus one point (the centre for areas).
# In the PS area only a box east of 34.85 E is taken: all of Judea and Samaria, none of Gaza.
JUDEA_SAMARIA_BOX = "31.30,34.85,32.60,35.60"  # south, west, north, east
QUERY = f"""
[out:json][timeout:120];
area["ISO3166-1"="IL"][admin_level=2]->.il;
area["ISO3166-1"="PS"]->.ps;
(
  nwr["natural"="spring"]["name"](area.il);
  nwr["tourism"="viewpoint"]["name"](area.il);
  nwr["tourism"="picnic_site"]["name"](area.il);
  nwr["natural"="spring"]["name"](area.ps)({JUDEA_SAMARIA_BOX});
  nwr["tourism"="viewpoint"]["name"](area.ps)({JUDEA_SAMARIA_BOX});
  nwr["tourism"="picnic_site"]["name"](area.ps)({JUDEA_SAMARIA_BOX});
);
out tags center;
"""


def fetch_elements() -> list[dict]:
    """Run the query, trying each server in turn until one answers."""
    errors = []
    for url in OVERPASS_URLS:
        for attempt in range(1, ATTEMPTS_PER_SERVER + 1):
            try:
                response = requests.post(
                    url,
                    data={"data": QUERY},
                    headers={"User-Agent": "coffee-corners (open-source learning project)"},
                    timeout=150,
                )
                response.raise_for_status()
                # A busy or broken server can answer "200 OK" with an error page or no elements.
                answer = response.json()
                if not answer.get("elements"):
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
    """Per kind: how many spots, and how many have a description or a photo."""
    return spots.groupby("kind").agg(
        spots=("osm_id", "count"),
        with_description=("description", "count"),
        with_photo=("image_url", "count"),
    )


if __name__ == "__main__":
    spots = build_table(fetch_elements())
    OUTPUT.parent.mkdir(exist_ok=True)
    # utf-8-sig so Hebrew shows correctly when the CSV is opened in Excel.
    spots.to_csv(OUTPUT, index=False, encoding="utf-8-sig")
    print(f"Saved {len(spots)} spots to {OUTPUT.relative_to(Path(__file__).parent)}\n")
    print(summarize(spots).to_string())
