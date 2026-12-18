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
"""Generate the local King County basemap. See basemap.md for usage and sources."""

import argparse
import gzip
import tempfile
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen

import mapbox_vector_tile as mvt
import mercantile
import numpy as np
import shapefile
import shapely as shp
from pmtiles.reader import Reader
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import write

YEAR = 2025
COUNTIES = (
    "53007",
    "53029",
    "53031",
    "53033",
    "53035",
    "53037",
    "53045",
    "53053",
    "53061",
    "53067",
    "53077",
)
ROADS = {"S1100": "primary", "S1200": "secondary", "S1400": "local", "S1630": "local"}
BOUNDS = (-122.8, 47.0, -121.0, 48.0)
ZOOMS = range(7, 14)
from benefitpredict.regions.wa import wa_data_root

OUTPUT = wa_data_root() / "king/map/king.pmtiles"
REGIONAL_CITIES = {
    "Auburn",
    "Bellevue",
    "Bremerton",
    "Burien",
    "Everett",
    "Federal Way",
    "Issaquah",
    "Kent",
    "Kirkland",
    "Lynnwood",
    "Redmond",
    "Renton",
    "Sammamish",
    "Shoreline",
    "Snoqualmie",
    "Woodinville",
}
FIELDS = {
    "parks": {},
    "water": {},
    "roads": {"class": "String", "name": "String"},
    "place": {"name": "String", "rank": "Number"},
}


def census(cache, layer, fips="53"):
    name = f"tl_{YEAR}_{fips}_{layer}.zip"
    path = cache / name
    if not path.exists():
        url = f"https://www2.census.gov/geo/tiger/TIGER{YEAR}/{layer.upper()}/{name}"
        print("Downloading", name, flush=True)
        with urlopen(url, timeout=120) as response:
            path.write_bytes(response.read())
    return shapefile.Reader(str(path))


def project(coords):
    lon, lat = np.radians(coords.T)
    return 6378137 * np.column_stack([lon, np.arcsinh(np.tan(lat))])


def features(
    cache,
    *,
    bounds=BOUNDS,
    counties=COUNTIES,
    major=("Seattle", "Tacoma"),
    regional=REGIONAL_CITIES,
):
    data = defaultdict(list)
    names = defaultdict(list)
    for county in counties:
        with census(cache, "areawater", county) as reader:
            for row in reader.iterShapeRecords(bbox=bounds):
                data["water"].append(shp.geometry.shape(row.shape))
    with census(cache, "arealm") as reader:
        for row in reader.iterShapeRecords(bbox=bounds):
            if row.record["MTFCC"].startswith("K218"):
                data["parks"].append(shp.geometry.shape(row.shape))
    with census(cache, "place") as reader:
        for row in reader.iterRecords():
            x, y = float(row["INTPTLON"]), float(row["INTPTLAT"])
            if not shp.contains_xy(shp.box(*bounds), x, y):
                continue
            name = row["NAME"]
            rank = 1 if name in major else 2 if name in regional else 3
            names["place"].append({"name": name, "rank": rank})
            data["place"].append(shp.Point(x, y))
    for county in counties:
        with census(cache, "roads", county) as reader:
            for row in reader.iterShapeRecords(bbox=bounds):
                kind = ROADS.get(row.record["MTFCC"])
                if kind:
                    data[kind].append(shp.geometry.shape(row.shape))
                    names[kind].append(row.record["FULLNAME"].replace("I- ", "I-"))

    trees = {}
    for key, items in data.items():
        shapes = shp.transform(items, project)
        if key != "place":
            shapes = shp.clip_by_rect(
                shapes, *shp.transform(shp.box(*bounds), project).bounds
            )
        if key in ("water", "parks"):
            # Dissolve county seams in Puget Sound before zoom-dependent simplification.
            shapes = shp.get_parts(shp.union_all(shp.make_valid(shapes)))
        trees[key] = shp.STRtree(shapes)
        print(key, len(shapes), flush=True)
    return trees, names


def at_zoom(trees, zoom):
    # A single Puget Sound polygon touches hundreds of tiles. Simplify it
    # once at each scale, keeping identical edges across tile boundaries.
    pixel = mercantile.CE / (512 * 2**zoom)
    result = trees.copy()
    for kind in ("water", "parks"):
        if kind not in trees:  # Some counties have no park landmarks.
            continue
        shapes = trees[kind].geometries
        shapes = shapes[shp.area(shapes) > 4 * pixel**2]
        simplified = shp.simplify(shapes, pixel * 0.45, preserve_topology=False)
        result[kind] = shp.STRtree(shp.get_parts(simplified))
    return result


def encode(tile, trees, names):
    bounds = mercantile.xy_bounds(tile)
    pixel = (bounds.right - bounds.left) / 512
    rect = shp.box(*bounds).buffer(8 * pixel).envelope
    layers = defaultdict(list)
    for kind, tree in trees.items():
        if kind == "local" and tile.z < 11:
            continue
        indices = np.sort(tree.query(rect))
        if not len(indices):
            continue
        shapes = tree.geometries[indices]
        if kind == "place":
            for point, i in zip(shapes, indices):
                if tile.z >= 6 + names[kind][i]["rank"]:
                    layers[kind].append(
                        {"geometry": point, "properties": names[kind][i]}
                    )
            continue
        if kind in ("water", "parks"):
            for part in shp.get_parts(shp.clip_by_rect(shapes, *rect.bounds)):
                if part.geom_type == "Polygon":
                    layers[kind].append({"geometry": part, "properties": {}})
        else:
            clipped = shp.clip_by_rect(shapes, *rect.bounds)
            lines, owners = shp.get_parts(
                shp.simplify(clipped, pixel * 0.45, preserve_topology=False),
                return_index=True,
            )
            # Group by street at the top zoom so line labels can follow
            # connected segments. Lower zooms only need the road class.
            groups = defaultdict(list)
            for line, owner in zip(lines, owners):
                name = names[kind][indices[owner]] if tile.z == ZOOMS[-1] else ""
                groups[name].append(line)
            for name, group in groups.items():
                props = {"class": kind}
                if name:
                    props["name"] = name
                geometry = shp.multilinestrings(group)
                if name and len(group) > 1:
                    geometry = shp.line_merge(geometry)
                layers["roads"].append({"geometry": geometry, "properties": props})
    if layers:
        data = mvt.encode(
            [{"name": k, "features": v} for k, v in layers.items()],
            default_options={"quantize_bounds": bounds},
        )
        return gzip.compress(data, compresslevel=6, mtime=0)


def verify(archive):
    """Check the final PMTiles index, projection and representative landmarks."""
    raw = archive.read_bytes()
    if len(raw) > 8_000_000:
        raise ValueError("Basemap exceeds the 8 MB full-download budget")
    reader = Reader(lambda pos, size: raw[pos : pos + size])
    for layer, lon, lat in [
        ("water", -122.25, 47.62),  # Lake Washington
        ("water", -122.092, 47.6),  # Lake Sammamish
        ("parks", -122.408, 47.661),  # Discovery Park
        ("place", -122.3515382, 47.6193352),  # Seattle
        ("roads", -122.33, 47.61),  # Downtown Seattle
    ]:
        tile = mercantile.tile(lon, lat, ZOOMS[-1])
        features = mvt.decode(gzip.decompress(reader.get(tile.z, tile.x, tile.y)))[
            layer
        ]["features"]
        if layer == "roads":
            ok = any(f["properties"].get("name") for f in features)
        elif layer == "place":
            ok = any(f["properties"]["name"] == "Seattle" for f in features)
        else:
            x, y = mercantile.xy(lon, lat)
            bounds = mercantile.xy_bounds(tile)
            scale = 4096 / (bounds.right - bounds.left)
            point = shp.Point((x - bounds.left) * scale, (y - bounds.bottom) * scale)
            ok = any(
                shp.geometry.shape(f["geometry"]).contains(point) for f in features
            )
        if not ok:
            raise ValueError(f"Missing {layer} near {lon}, {lat}")


def build(cache):
    trees, names = features(cache)
    archive_map(OUTPUT, BOUNDS, (-122.26, 47.58, 10), trees, names, verify)


def archive_map(output, bounds, center, trees, names, validate):
    header = {
        "tile_compression": Compression.GZIP,
        "tile_type": TileType.MVT,
        "center_lon_e7": round(center[0] * 1e7),
        "center_lat_e7": round(center[1] * 1e7),
        "center_zoom": center[2],
    }
    for k, v in zip(["min_lon_e7", "min_lat_e7", "max_lon_e7", "max_lat_e7"], bounds):
        header[k] = round(v * 1e7)
    metadata = {
        "attribution": f"U.S. Census Bureau · TIGER/Line {YEAR}",
        "vector_layers": [{"id": k, "fields": v} for k, v in FIELDS.items()],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        archive = Path(tmp) / output.name
        with write(str(archive)) as writer:
            for zoom in ZOOMS:
                print("Zoom", zoom, flush=True)
                layers = at_zoom(trees, zoom)
                tiles = mercantile.tiles(*bounds, zooms=zoom)
                for tile_id, tile in sorted(
                    (zxy_to_tileid(t.z, t.x, t.y), t) for t in tiles
                ):
                    data = encode(tile, layers, names)
                    if data:
                        writer.write_tile(tile_id, data)
            writer.finalize(header, metadata)
        print(archive.stat().st_size, "bytes")
        validate(archive)
        archive.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Keep Census ZIP files for reuse")
    args = parser.parse_args()
    if args.cache:
        args.cache.mkdir(parents=True, exist_ok=True)
        build(args.cache)
    else:
        with tempfile.TemporaryDirectory() as cache:
            build(Path(cache))
