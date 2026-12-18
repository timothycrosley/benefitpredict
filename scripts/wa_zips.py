# /// script
# requires-python = ">=3.12"
# dependencies = ["pyshp==3.1.14", "shapely==2.2.0"]
# ///
"""Estimate Washington county from Census ZIP area, retaining cross-county ambiguity."""

import argparse
import csv
import io
import json
import tempfile
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen

from benefitpredict.regions.wa import wa_data_root

SOURCE = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt"
PLACE_SOURCE = SOURCE.replace("county20", "place20")
TIGER = "https://www2.census.gov/geo/tiger/TIGER2025"
DATA = wa_data_root() / "data"


def crosswalk(raw):
    overlaps = defaultdict(list)
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter="|"):
        code, county = row["GEOID_ZCTA5_20"], row["GEOID_COUNTY_20"]
        area = int(row["AREALAND_PART"])
        if code and area > 0:
            overlaps[code].append(
                (area, county, row["NAMELSAD_COUNTY_20"].removesuffix(" County"))
            )
    ordered = {
        z: [
            name
            for _, fips, name in sorted(rows, reverse=True)
            if fips.startswith("53")
        ]
        for z, rows in overlaps.items()
        if max(rows)[1].startswith("53")
    }
    return (
        {z: names[0] for z, names in ordered.items()},
        {z: names for z, names in ordered.items() if len(names) > 1},
    )


def download(path, url):
    if not path.exists():
        with urlopen(url, timeout=120) as response:
            path.write_bytes(response.read())
    return path


def city_counties(shared, cache):
    import shapefile
    import shapely

    # Limit eligible names to places with positive land area in that ZIP.
    codes = defaultdict(set)
    with download(cache / "place.txt", PLACE_SOURCE).open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f, delimiter="|"):
            z = row["GEOID_ZCTA5_20"]
            if (
                z in shared
                and row["GEOID_PLACE_20"].startswith("53")
                and int(row["AREALAND_PART"]) > 0
            ):
                codes[row["GEOID_PLACE_20"]].add(z)

    def reader(layer, fips):
        name = f"tl_2025_{fips}_{layer}.zip"
        return shapefile.Reader(
            str(download(cache / name, f"{TIGER}/{layer.upper()}/{name}"))
        )

    polygons = {}
    with reader("county", "us") as counties:
        for row in counties.iterRecords(fields=["STATEFP", "NAME"]):
            if row["STATEFP"] == "53":
                polygons[row["NAME"]] = shapely.geometry.shape(counties.shape(row.oid))
    shapely.prepare(list(polygons.values()))
    result = defaultdict(dict)
    with reader("place", "53") as places:
        for row in places.iterRecords():
            x, y = float(row["INTPTLON"]), float(row["INTPTLAT"])
            for z in codes.get(row["GEOID"], ()):
                for county in shared[z]:
                    if shapely.contains_xy(polygons[county], x, y):
                        name = row["NAME"].upper()
                        if result[z].setdefault(name, county) != county:
                            raise ValueError(f"Ambiguous place {z} {name}")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--file", type=Path, help="Previously downloaded Census relationship file"
    )
    parser.add_argument(
        "--cache", type=Path, help="Reuse Census relationship files and TIGER archives"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        cache = args.cache or Path(temp)
        cache.mkdir(parents=True, exist_ok=True)
        primary, shared = crosswalk(
            (args.file or download(cache / "zip.txt", SOURCE)).read_bytes()
        )
        cities = city_counties(shared, cache)
    if len(cities) < 50:
        raise ValueError("Review Census city coverage")
    if len(set(primary.values())) != 39 or len(primary) < 600 or not shared:
        raise ValueError("Unexpected Census county coverage")
    for filename, content in (
        ("zip-counties", primary),
        ("shared-zips", shared),
        ("zip-cities", cities),
    ):
        (DATA / f"{filename}.json").write_text(
            json.dumps(content, sort_keys=True, separators=(",", ":")) + "\n"
        )
