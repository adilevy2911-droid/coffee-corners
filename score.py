"""Coffee score: how good is it to brew coffee outdoors right now, from 0 to 10.

The score is relative to the season. A summer evening in the shade with a breeze
can score 10 even though a spring morning is "objectively" nicer, because users
want to know where to go given the season they are in.

How it works:
  1. A dry hour starts from a base of 6 points.
  2. Seasonal bonuses add up to 4 more points (what makes coffee outside
     pleasant is different in summer and in winter).
  3. Discomforts take points off in any season: strong wind, cold, heat.
  4. Rain scales the whole score down.
"""

from datetime import datetime

DRY_BASE = 6.0

# Seasons in Israel, by month.
SUMMER_MONTHS = {6, 7, 8, 9}
WINTER_MONTHS = {12, 1, 2}

# Rain chance up to this counts as dry; above it the score shrinks linearly
# until 100% rain, which gives 0.
DRY_RAIN_PCT = 20

# Discomforts, in any season.
WINDY_KMH = 20  # papers fly, a camping stove struggles
STORMY_KMH = 30  # hard to sit at all
HOT_C = 32
COLD_C = 10
WINTER_COLD_C = 8  # in winter people dress for it, so "cold" starts lower


def season_of(when: datetime) -> str:
    if when.month in SUMMER_MONTHS:
        return "summer"
    if when.month in WINTER_MONTHS:
        return "winter"
    return "transition"


def bonus_checks(
    season: str, hour: int, temp_c: float, wind_kmh: float, cloud_cover_pct: float, shaded: bool
) -> list[tuple[str, float, bool]]:
    """The season's bonus checks: (letter, points, passed) for each.

    The letter names the check, so the website can explain a score:
      summer:     D shade, B breeze (10-20 km/h), O outside the hot hours (before 11, from 16),
                  F not too hot (30 C or less)
      winter:     S sun (cloud under 50%, not shaded), C calm (wind under 15), W warm hours (11-15),
                  M mild (14 C or more)
      transition: T mild (15-26 C), L light wind (under 15)
    """
    if season == "summer":
        # Escape the heat: shade, a cooling breeze, the hours outside midday, a cooler day.
        return [
            ("D", 1, shaded),
            ("B", 1, 10 <= wind_kmh < WINDY_KMH),
            ("O", 1, hour < 11 or hour >= 16),
            ("F", 1, temp_c <= 30),
        ]
    if season == "winter":
        # Catch the warmth: sun on you, little wind, the warmest hours, a mild day.
        return [
            ("S", 1, cloud_cover_pct < 50 and not shaded),
            ("C", 1, wind_kmh < 15),
            ("W", 1, 11 <= hour < 15),
            ("M", 1, temp_c >= 14),
        ]
    # Spring and autumn: mild temperature and a calm day are enough.
    return [("T", 2, 15 <= temp_c <= 26), ("L", 2, wind_kmh < 15)]


def penalties(season: str, temp_c: float, wind_kmh: float) -> list[tuple[str, float]]:
    """Discomforts that take points off: (letter, points).
      X stormy wind (30+ km/h) -4, G strong wind (20-29) -2, K cold -2, H hot (over 32 C) -2
    """
    found = []
    if wind_kmh >= STORMY_KMH:
        found.append(("X", 4))
    elif wind_kmh >= WINDY_KMH:
        found.append(("G", 2))
    if temp_c < (WINTER_COLD_C if season == "winter" else COLD_C):
        found.append(("K", 2))
    if temp_c > HOT_C:
        found.append(("H", 2))
    return found


def score_reasons(when: datetime, temp_c: float, wind_kmh: float, cloud_cover_pct: float, shaded: bool) -> str:
    """Why an hour got its score, as a short code for the website. Bonus checks: upper case
    passed, lower case missed. Then each discomfort after a minus. "SCwM-G" in winter means
    sunny, calm, outside the warm hours, mild, and strong wind."""
    season = season_of(when)
    checks = bonus_checks(season, when.hour, temp_c, wind_kmh, cloud_cover_pct, shaded)
    code = "".join(letter if passed else letter.lower() for letter, _, passed in checks)
    return code + "".join("-" + letter for letter, _ in penalties(season, temp_c, wind_kmh))


def dryness(rain_chance_pct: float) -> float:
    """1.0 when dry, falling to 0.0 at 100% chance of rain."""
    if rain_chance_pct <= DRY_RAIN_PCT:
        return 1.0
    return (100 - rain_chance_pct) / (100 - DRY_RAIN_PCT)


def coffee_score(
    when: datetime,
    temp_c: float,
    wind_kmh: float,
    rain_chance_pct: float,
    cloud_cover_pct: float,
    shaded: bool,
) -> float:
    """Return a score from 0 (stay home) to 10 (go now) for one hour at one spot."""
    season = season_of(when)
    checks = bonus_checks(season, when.hour, temp_c, wind_kmh, cloud_cover_pct, shaded)
    bonus = sum(points for _, points, passed in checks if passed)
    penalty = sum(points for _, points in penalties(season, temp_c, wind_kmh))
    score = max(DRY_BASE + bonus - penalty, 0) * dryness(rain_chance_pct)
    return round(min(score, 10.0), 1)


def weather_comfort(when: datetime, temp_c: float, wind_kmh: float, cloud_cover_pct: float) -> float:
    """0 to 1: how close the weather is to this season's ideal.

    Not part of the coffee score. Used only to order spots that share the same
    score, so that among many 10s the nicest weather comes first.
    """

    def closeness(value: float, ideal: float, spread: float) -> float:
        return max(0.0, 1 - abs(value - ideal) / spread)

    season = season_of(when)
    if season == "summer":
        # Cooler is better, and a real breeze beats still air.
        parts = [closeness(temp_c, 24, 12), closeness(wind_kmh, 18, 18)]
    elif season == "winter":
        # Warmer is better, calm is better, and sunshine is better.
        parts = [closeness(temp_c, 22, 12), closeness(wind_kmh, 0, 25), 1 - cloud_cover_pct / 100]
    else:
        parts = [closeness(temp_c, 21, 10), closeness(wind_kmh, 5, 25)]
    return round(sum(parts) / len(parts), 3)


if __name__ == "__main__":
    # (description, when, temp C, wind km/h, rain %, cloud cover %, shaded spot)
    samples = [
        ("Summer evening, shaded spring, breeze", datetime(2026, 8, 12, 18), 30, 18, 0, 10, True),
        ("Summer noon, open viewpoint, still air", datetime(2026, 8, 12, 13), 35, 5, 0, 0, False),
        ("Winter noon, sunny clearing, calm", datetime(2026, 1, 14, 12), 14, 8, 0, 20, False),
        ("Winter morning, shaded grove, windy", datetime(2026, 1, 14, 8), 9, 20, 10, 60, True),
        ("Spring morning, mild and calm", datetime(2026, 4, 5, 9), 20, 8, 0, 30, False),
        ("First autumn rain", datetime(2026, 11, 3, 10), 18, 15, 60, 90, False),
        ("Winter storm", datetime(2026, 1, 20, 14), 12, 40, 90, 100, False),
    ]
    for name, when, temp, wind, rain, cloud, shaded in samples:
        score = coffee_score(when, temp, wind, rain, cloud, shaded)
        reasons = score_reasons(when, temp, wind, cloud, shaded)
        print(f"{name:<40} {season_of(when):<10} ->  {score:<5} {reasons}")
