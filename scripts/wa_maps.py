# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "mapbox-vector-tile==2.3.0",
#   "mercantile==1.2.1",
#   "numpy>=2",
#   "pmtiles==3.8.2",
#   "pyshp==3.1.14",
#   "shapely==2.2.0",
# ]
# ///
"""Build one standalone map per Washington county outside King. See wa_maps.md."""

import argparse
import gzip
import multiprocessing
import tempfile
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import mapbox_vector_tile as mvt
import mercantile
import shapely
from basemap import ZOOMS, archive_map, census, features
from pmtiles.reader import Reader

from benefitpredict.regions.wa import wa_data_root

ROOT = wa_data_root()
MAJOR = {
    "Seattle",
    "Tacoma",
    "Spokane",
    "Vancouver",
    "Bellingham",
    "Yakima",
    "Olympia",
    "Kennewick",
    "Everett",
    "Wenatchee",
    "Port Angeles",
    "Walla Walla",
    "Moses Lake",
    "Pullman",
    "Aberdeen",
    "Longview",
    "Bremerton",
    "Ellensburg",
    "Omak",
    "Colville",
}
REGIONAL = {
    "Ritzville",
    "Asotin",
    "Prosser",
    "Chelan",
    "Waterville",
    "Dayton",
    "Republic",
    "Pasco",
    "Pomeroy",
    "Ephrata",
    "Montesano",
    "Coupeville",
    "Port Townsend",
    "Port Orchard",
    "Goldendale",
    "Chehalis",
    "Davenport",
    "Shelton",
    "Okanogan",
    "South Bend",
    "Newport",
    "Friday Harbor",
    "Mount Vernon",
    "Stevenson",
    "Snohomish",
    "Cathlamet",
    "Colfax",
    "Anacortes",
    "Burlington",
    "Oak Harbor",
    "Sequim",
    "Richland",
    "Centralia",
    "Ocean Shores",
    "Cle Elum",
    "Lacey",
    "Marysville",
    "Camas",
    "Puyallup",
    "Bellevue",
    "Sunnyside",
    "Spokane Valley",
    "Forks",
    "East Wenatchee",
    "Clarkston",
    "Mercer Island",
    "Bainbridge Island",
    "Poulsbo",
}


def counties(cache):
    result = {}
    with census(cache, "county", "us") as reader:
        for row in reader.iterRecords(fields=["STATEFP", "NAME", "GEOID"]):
            if row["STATEFP"] != "53":
                continue
            slug = row["NAME"].lower().replace(" ", "-")
            result[slug] = (row["GEOID"], tuple(reader.shape(row.oid).bbox))
    if len(result) != 39 or "king" not in result:
        raise ValueError("Unexpected WA counties in Census data")
    return result


def verify(path, point, bounds):
    raw = path.read_bytes()
    if len(raw) > 8_000_000:
        raise ValueError(f"Above 8 MB limit: {path}")
    reader = Reader(lambda p, s: raw[p : p + s])
    header = reader.header()
    if (header["min_zoom"], header["max_zoom"]) != (ZOOMS[0], ZOOMS[-1]):
        raise ValueError(f"Unexpected zooms in {path}")
    for k, v in zip(["min_lon_e7", "min_lat_e7", "max_lon_e7", "max_lat_e7"], bounds):
        if header[k] != round(v * 1e7):
            raise ValueError(f"Unexpected bounds in {path}")
    tile = mercantile.tile(*point, ZOOMS[-1])
    data = reader.get(tile.z, tile.x, tile.y)
    if not data or "place" not in mvt.decode(gzip.decompress(data)):
        raise ValueError(f"Missing town in {path}")
    for t in mercantile.tiles(*bounds, zooms=ZOOMS[-1]):
        data = reader.get(t.z, t.x, t.y)
        if data and any(
            f["properties"].get("name")
            for f in mvt.decode(gzip.decompress(data))
            .get("roads", {})
            .get("features", [])
        ):
            return
    raise ValueError(f"Missing named roads in {path}")


def extent(slug, areas):
    _, (w, s, e, n) = areas[slug]
    bounds = w - 0.045, s - 0.035, e + 0.045, n + 0.035
    neighbors = sorted(
        fips
        for fips, b in areas.values()
        if shapely.box(*b).intersects(shapely.box(*bounds))
    )
    return bounds, neighbors


def build(slug, cache, areas):
    bounds, neighbors = extent(slug, areas)
    w, s, e, n = bounds
    trees, names = features(
        cache, bounds=bounds, counties=neighbors, major=MAJOR, regional=REGIONAL
    )
    x, y = mercantile.xy((w + e) / 2, (s + n) / 2)
    nearest = trees["place"].nearest(shapely.Point(x, y))
    town = trees["place"].geometries[nearest]
    point = mercantile.lnglat(town.x, town.y)
    output = ROOT / slug / "map/county.pmtiles"
    archive_map(
        output,
        bounds,
        ((w + e) / 2, (s + n) / 2, 8),
        trees,
        names,
        partial(verify, point=point, bounds=bounds),
    )
    print("Saved", slug, output.stat().st_size, flush=True)


def main(args, cache):
    cache.mkdir(parents=True, exist_ok=True)
    areas = counties(cache)
    choices = sorted(set(areas) - {"king"})
    slugs = sorted(set(args.counties)) if args.counties else choices
    if not set(slugs) <= set(choices):
        raise ValueError("Use Washington county slugs excluding King")
    # Cache once before concurrent workers read the same neighboring counties.
    for layer in ("place", "arealm"):
        census(cache, layer).close()
    for fips in sorted({fips for slug in slugs for fips in extent(slug, areas)[1]}):
        for layer in ("roads", "areawater"):
            census(cache, layer, fips).close()
    with ProcessPoolExecutor(
        max_workers=args.jobs, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        list(pool.map(partial(build, cache=cache, areas=areas), slugs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "counties", nargs="*", help="County slugs (default all except King)"
    )
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        main(args, args.cache or Path(tmp))
