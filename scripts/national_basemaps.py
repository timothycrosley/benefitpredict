"""Build local road, land and town layers. Run with uv run --script scripts/national_basemaps.py."""
# /// script
# requires-python = ">=3.11"
# dependencies = ["shapely>=2", "pyshp>=2.3"]
# ///

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import shapefile
import shapely as geo

ROOT = Path(__file__).resolve().parents[1]
US = ROOT / "site/us"
CACHE = ROOT / "build/localmap"
TIGER = "https://www2.census.gov/geo/tiger/"
COUNTIES = TIGER + "GENZ2025/shp/cb_2025_us_county_500k.zip"
TOWNS = TIGER + "GENZ2025/shp/cb_2025_us_place_500k.zip"
ROADS = TIGER + "TIGER2025/PRISECROADS/tl_2025_{}_prisecroads.zip"


def fetch(url):
    path = CACHE / url.split("/")[-1]
    if not path.exists():
        tmp = path.with_suffix(".part")
        subprocess.run(["curl", "-fsSL", "--retry", "3", url, "-o", tmp], check=True)
        tmp.replace(path)
    return path


def download():
    CACHE.mkdir(parents=True, exist_ok=True)
    states = sorted({p.stem[:2] for p in (US / "places").glob("?????.json")})
    with ThreadPoolExecutor(4) as pool:
        return list(
            pool.map(fetch, [COUNTIES, TOWNS] + [ROADS.format(s) for s in states])
        )


def geometry(record):
    return geo.geometry.shape(record.shape.__geo_interface__)


def index(entries):
    shapes, attributes = zip(*entries)
    tree = geo.STRtree(shapes)

    def nearby(bounds):
        for i in sorted(tree.query(bounds)):
            yield shapes[i], attributes[i]

    return nearby


def lines(shape, kind):
    if shape.is_empty:
        return
    if shape.geom_type == kind:
        yield shape
    elif hasattr(shape, "geoms"):
        for part in shape.geoms:
            yield from lines(part, kind)


def points(line):
    return [[round(y, 4), round(x, 4)] for x, y in line.coords]


def roads(files):
    for file in files:
        with shapefile.Reader(str(file)) as reader:
            for row in reader.iterShapeRecords():
                name = row.record["FULLNAME"] or ""
                route = re.fullmatch(
                    r"(I-|US Hwy |State Rte |State Hwy ) *(\d+[A-Z]?)", name
                )
                label = None
                if route:
                    label = {"I-": "I-", "US Hwy ": "US "}.get(route[1], "") + route[2]
                yield geometry(row), (row.record["MTFCC"] == "S1100", label)


def towns(file):
    with shapefile.Reader(str(file)) as reader:
        for row in reader.iterShapeRecords():
            if row.record["STATEFP"] not in ("72", "78"):
                yield (
                    geometry(row).representative_point(),
                    (row.record["ALAND"], row.record["NAME"]),
                )


def build():
    counties, places, *files = download()
    target = US / "basemaps"
    target.mkdir(exist_ok=True)
    with shapefile.Reader(str(counties)) as reader:
        shapes = {
            row.record["GEOID"]: geometry(row) for row in reader.iterShapeRecords()
        }
    # Connecticut marketplace IDs still use the former eight counties.
    legacy = fetch(TIGER + "GENZ2021/shp/cb_2021_us_county_500k.zip")
    shapes = {k: v for k, v in shapes.items() if not k.startswith("09")}
    with shapefile.Reader(str(legacy)) as reader:
        for row in reader.iterShapeRecords():
            if row.record["STATEFP"] == "09":
                shapes[row.record["GEOID"]] = geometry(row)
    land = index((s, code) for code, s in shapes.items())
    cities = index(towns(places))
    highways = index(roads(files))
    for path in sorted((US / "places").glob("?????.json")):
        code = path.stem
        if code not in shapes:
            raise ValueError(f"Missing boundary for {code}")
        county = shapes[code]
        west, south, east, north = county.bounds
        if east - west > 180:
            east = -130
        span = max(east - west, north - south, 0.15)
        pad = span * 0.23
        bounds = geo.box(west - pad, south - pad, east + pad, north + pad)
        detail = min(0.006, span / 1600)
        data = {"land": [], "county": [], "roads": [], "highways": []}
        data["extent"] = [round(n, 4) for n in bounds.bounds]
        for area, key in land(bounds):
            for poly in lines(geo.clip_by_rect(area, *bounds.bounds), "Polygon"):
                if poly.area > detail**2 * 3:
                    data["county" if key == code else "land"].append(
                        points(poly.exterior.simplify(detail))
                    )
        seen = set()
        routes = {}
        for road, (primary, label) in highways(bounds):
            for part in lines(geo.clip_by_rect(road, *bounds.bounds), "LineString"):
                if part.length < detail * 2:
                    continue
                line = points(part.simplify(detail * 1.6).normalize())
                if label and part.length > routes.get(label, (detail * 20,))[0]:
                    pt = part.interpolate(0.5, normalized=True)
                    routes[label] = (part.length, round(pt.y, 4), round(pt.x, 4))
                key = str(line)
                if key not in seen:
                    data["highways" if primary else "roads"].append(line)
                    seen.add(key)
        data["routes"] = [
            [label, y, x]
            for label, (_, y, x) in sorted(
                routes.items(), key=lambda item: -item[1][0]
            )[:40]
        ]
        ranked = sorted(
            ((area, name, p) for p, (area, name) in cities(bounds)),
            reverse=True,
            key=lambda item: item[0],
        )
        data["towns"] = [
            [name, round(p.y, 4), round(p.x, 4)] for _, name, p in ranked[:160]
        ]
        (target / path.name).write_text(json.dumps(data, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    build()
