"""Build static King County address points after community.py and finder_matches.py.

Run uv run --frozen python scripts/locations.py. Use --cache DIR to share a
centers.csv snapshot with community.py. The Census batch contains only public
facility addresses, never names, plan choices or visitor data. The Census
benchmark interpolates street addresses, so points are approximate. These are
display coordinates, never evidence of network status or service availability.
"""
import argparse
import csv
import io
import json
import tempfile
from datetime import date
from pathlib import Path

import httpx

if __package__:
    from .community import DATA, HRSA, csv_rows, download
else:
    from community import DATA, HRSA, csv_rows, download

CENSUS = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
BENCHMARK = "Public_AR_Current"
# Reviewed Census street variants only. Require the same ZIP and full pair,
# so a changed input or different fuzzy suggestion requires a new review.
VARIANTS = {
    "202 NORTH DIVISION STREET PLAZA ONE": "202 N DIVISION ST",
    "747 BROADWAY": "747 BROADWAY AVE",
    "751 NE BLAKELY DR": "751 NE BLAKLEY",
    "4800 SAND POINT WAY NE, PO BOX C-5371": "4800 SAND POINT WAY NE",
    "2600 SOUTHWEST HOLDEN": "2600 SW HOLDEN ST",
    "400 COSTCO DR": "400 COSCO DR",
    "1400 HARVEY RD NE": "1400 HARVEY RD",
    "26705 BLACK DIAMOND RD SE": "26705 MAPLE VALLEY BLACK DIAMOND RD SE",
    "6300 E LAKE SAMMAMISH PKWY": "6300 E LAKE SAMMAMISH PKWY SE",
    "8500 15TH AVE NW STE A": "8500 15TH AVE NW",
    "26520 MAPLE VALLEY BLACK": "26520 MAPLE VALLEY BLACK DIAMOND RD SE",
    "6100 E LAKE SAMMAMISH PKWY": "6100 E LAKE SAMMAMISH PKWY SE",
    "1600 E OLIVE ST BLDG D": "1600 E OLIVE ST",
    "3639 MARTIN LUTHER KING JR WAY": "3639 MARTIN LUTHER KING JR WAY S",
    "19150 WOODINVILLE DUVALL RD": "19150 NE WOODINVILLE DUVALL RD",
    "460 SW MOUNT BLVD": "460 SW MOUNT SI BLVD",
}


def point(x, y):
    x, y = float(x), float(y)
    if not (-122.6 <= x <= -121 and 47.05 <= y <= 47.81):
        raise ValueError(f"Review coordinates outside King County bounds: {x}, {y}")
    return [round(x, 6), round(y, 6)]


def centers(path, sites):
    keys = {"|".join((s["name"], s["address"], s["zip"])) for s in sites}
    result = {}
    for row in csv_rows(path):
        if row["Site Status Description"] != "Active" or row["State and County Federal Information Processing Standard Code"] != "53033":
            continue
        key = "|".join((row["Site Name"], row["Site Address"], row["Site Postal Code"][:5]))
        x = row["Geocoding Artifact Address Primary X Coordinate"]
        y = row["Geocoding Artifact Address Primary Y Coordinate"]
        if key in keys and x and y:
            result[key] = point(x, y)
    return result


def parse_batch(text, addresses):
    seen, result = set(), {}
    for row in csv.reader(io.StringIO(text)):
        uid, _, status = row[:3]
        if uid in seen or uid not in addresses:
            raise ValueError("Unexpected Census response ID")
        seen.add(uid)
        if status != "Match":
            continue
        street, _, zipcode = addresses[uid]
        quality, matched, coords = row[3:6]
        if not matched.endswith(", WA, " + zipcode):
            continue
        if quality == "Exact" or (quality == "Non_Exact" and VARIANTS.get(street.upper()) == matched.split(",")[0]):
            result[uid] = point(*coords.split(","))
    if seen != addresses.keys():
        raise ValueError("Incomplete Census batch")
    return result


def geocode(addresses):
    data = io.StringIO()
    writer = csv.writer(data)
    for uid, (street, city, zipcode) in addresses.items():
        writer.writerow([uid, street, city, "WA", zipcode])
    response = httpx.post(CENSUS, data={"benchmark": BENCHMARK}, timeout=120,
                          files={"addressFile": ("addresses.csv", data.getvalue(), "text/csv")})
    response.raise_for_status()
    return parse_batch(response.text, addresses)


def build(data, cache):
    community = json.loads((data / "community.json").read_text())
    stores = json.loads((data / "pharmacies.json").read_text())["rows"]
    finder = json.loads((data / "pharmacy-finders.json").read_text())
    result = {
        "checked": date.today().isoformat(),
        "sources": {"hrsa": HRSA, "census": CENSUS, "benchmark": BENCHMARK,
                    "regence": "https://www.shop.regence.com/individual/pharmacy",
                    "finderChecked": finder["checked"]},
        "centers": centers(download(cache, "centers.csv", HRSA), community["centers"]),
        "hospitals": {}, "pharmacies": {},
    }
    addresses = {ccn: (h["address"], h["city"], h["zip"]) for ccn, h in community["hospitals"].items()}
    pending = {}
    for i, store in enumerate(stores):
        key = "|".join((store["name"], store["street"], store["zip"]))
        listing = finder["matches"].get(key, {}).get("regence")
        if isinstance(listing, dict) and listing.get("point") and listing["npi"] in store.get("npi", "").split(", "):
            result["pharmacies"][key] = point(*listing["point"])
        else:
            pending[str(i)] = key
            addresses[str(i)] = (store["street"], store["city"], store["zip"])
    for uid, coords in geocode(addresses).items():
        if uid in pending:
            result["pharmacies"][pending[uid]] = coords
        else:
            result["hospitals"][uid] = coords
    for kind, rows in [("centers", community["centers"]), ("hospitals", community["hospitals"]), ("pharmacies", stores)]:
        print(f"{kind}: {len(result[kind])}/{len(rows)}")
        if not rows or len(result[kind]) < 0.9 * len(rows):
            raise ValueError(f"Review low map coverage for {kind}")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--data", type=Path, default=DATA)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        cache = args.cache or Path(temp)
        cache.mkdir(parents=True, exist_ok=True)
        locations = build(args.data, cache)
    target = args.data / "locations.json"
    target.with_suffix(".tmp").write_text(json.dumps(locations, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n")
    target.with_suffix(".tmp").replace(target)
