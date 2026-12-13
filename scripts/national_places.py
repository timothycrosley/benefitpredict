# /// script
# requires-python = ">=3.12"
# dependencies = ["pyshp==3.1.14", "shapely==2.2.0"]
# ///
"""Build independently loaded county directories. A listing never implies plan participation."""

import argparse
import csv
import gzip
import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

from national_address import street_keys

ROOT = Path(__file__).resolve().parents[1]
US = ROOT / "site/us"
RAW = Path.home() / ".cache/benefitpredict/raw"


def pharmacies(archive, output):
    with ZipFile(archive) as z, output.with_suffix(".tmp").open("w") as out:
        (name,) = [
            n
            for n in z.namelist()
            if n.startswith("npidata_pfile_")
            and n.endswith(".csv")
            and "header" not in n
        ]
        import io

        aliases = {}
        (alias_file,) = [
            n
            for n in z.namelist()
            if n.startswith("othername_pfile_")
            and n.endswith(".csv")
            and "header" not in n
        ]
        with z.open(alias_file) as a:
            for npi, alias, kind, created in csv.reader(
                io.TextIOWrapper(a, encoding="utf-8-sig")
            ):
                if kind == "3" and alias.strip():
                    aliases[npi] = alias
        with z.open(name) as src:
            cols = next(csv.reader([next(src).decode("utf-8-sig")]))
            indexes = [
                i
                for i, k in enumerate(cols)
                if k.startswith("Healthcare Provider Taxonomy Code_")
            ]
            assert len(indexes) == 15 and cols[39] == "NPI Deactivation Date"
            writer = csv.writer(out)
            for line in src:
                if b"3336C0003X" not in line:
                    continue
                r = next(csv.reader([line.decode()]))
                if (
                    r[1] == "2"
                    and not r[39]
                    and any(r[i] == "3336C0003X" for i in indexes)
                ):
                    writer.writerow(
                        [
                            r[31],
                            r[32][:5],
                            aliases.get(r[0], r[4]),
                            r[28],
                            r[30],
                            r[34],
                            r[0],
                        ]
                    )
    output.with_suffix(".tmp").replace(output)


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n")


def zip_info(cache, raw, index):
    centers = {
        r["GEOID"]: [round(float(r["INTPTLAT"]), 4), round(float(r["INTPTLONG"]), 4)]
        for r in csv.DictReader((raw / "reference/zcta.txt").open(), delimiter="|")
    }
    options = defaultdict(list)
    with (cache / "tab20_zcta520_county20_natl.txt").open(encoding="utf-8-sig") as src:
        for r in csv.DictReader(src, delimiter="|"):
            fips = r["GEOID_COUNTY_20"]
            z = r["GEOID_ZCTA5_20"]
            if z and fips in index and z in centers and int(r["AREALAND_PART"]) > 0:
                options[index[fips], z].append((int(r["AREALAND_PART"]), fips))
    return {(s, z): max(items)[1] for (s, z), items in options.items()}, centers


def outlines(cache, index):
    import shapefile
    from shapely.geometry import shape

    with shapefile.Reader(str(cache / "cb_2025_us_county_500k.zip")) as reader:
        for row in reader.iterShapeRecords():
            fips = row.record["GEOID"]
            if fips not in index:
                continue
            geo = shape(row.shape.__geo_interface__)
            x, y, a, b = geo.bounds
            if a - x > 180:
                continue
            reduced = geo.simplify(max(a - x, b - y) / 360)
            polys = reduced.geoms if reduced.geom_type == "MultiPolygon" else [reduced]
            yield (
                fips,
                [
                    [[round(lat, 4), round(lon, 4)] for lon, lat in p.exterior.coords]
                    for p in polys
                    if p.area > geo.area / 500
                ],
            )


def pharmacy_levels(cache):
    by_npi = json.loads((cache / "pharmacy-tiers.json").read_bytes())
    levels = defaultdict(dict)
    with (cache / "pharmacies.csv").open() as src:
        for state, z, name, address, city, phone, npi in csv.reader(src):
            if npi not in by_npi:
                continue
            entry = levels[state, name, address, city, z, phone]
            for pid, value in by_npi[npi].items():
                if entry.setdefault(pid, value) != value:
                    entry[pid] = "?"
    return levels


def attach_levels(local, state, levels):
    # The mask follows each site's own match group, including year suffixes.
    masks = {}
    for i, row in enumerate(local["sites"]):
        if row[0] != "Pharmacy" or not isinstance(row[6], int):
            continue
        entry = levels.get((state, *row[1:6]))
        if entry:
            mask = "".join(entry.get(pid, "-") for pid in local["matches"][row[6]])
            if mask.strip("-"):
                masks.setdefault((row[6], mask), []).append(i)
    if masks:
        local["pharmacyLevels"] = [
            [group, mask, rows] for (group, mask), rows in masks.items()
        ]
    else:
        local.pop("pharmacyLevels", None)


def locations(cache, community, raw, index, postal, centers, out):
    counties = {f: {"sites": [], "points": {}} for f in index}
    for f, border in outlines(cache, index):
        counties[f]["border"] = border

    def add(
        kind, state, z, name, address, city, phone, extra="", county="", point=None
    ):
        fips = county if index.get(county) == state else postal.get((state, z))
        if fips and name:
            d = counties[fips]
            if z in centers:
                d["points"][z] = centers[z]
            d["sites"].append([kind, name, address, city, z, phone, extra, point])

    for r in records(community / "centers.csv"):
        if r["Site Status Description"] != "Active":
            continue
        pt = [r[f"Geocoding Artifact Address Primary {k} Coordinate"] for k in "YX"]
        add(
            "Health center",
            r["Site State Abbreviation"],
            r["Site Postal Code"][:5],
            r["Site Name"],
            r["Site Address"],
            r["Site City"],
            r["Site Telephone Number"],
            county=r["State and County Federal Information Processing Standard Code"],
            point=[round(float(x), 5) for x in pt] if all(pt) else None,
        )
    for r in records(community / "Hospital_General_Information_2.csv"):
        rating = r["Hospital overall rating"]
        info = r["Hospital Type"] + (
            " · CMS rating " + rating + "/5" if rating.isdigit() else ""
        )
        add(
            "Hospital",
            r["State"],
            r["ZIP Code"],
            r["Facility Name"],
            r["Address"],
            r["City/Town"],
            r["Telephone Number"],
            info,
        )
    levels = pharmacy_levels(cache)
    listed = json.loads((cache / "listed.json").read_text())
    allowed = {}
    for fips, local in counties.items():
        local["matches"] = {}
        state = index[fips]
        key = json.loads((US / "data" / (state + ".json")).read_bytes())[fips][2]
        allowed[fips] = {
            p["id"]
            for p in json.loads((US / "data" / state / (key + ".json")).read_bytes())[
                "plans"
            ]
        }
    for file in (US / "data").glob("??27/*.json"):
        if file.stem in allowed:
            allowed[file.stem].update(
                p["id"] + "@27" for p in json.loads(file.read_bytes())["plans"]
            )
    with (cache / "pharmacies.csv").open() as src:
        for state, z, name, address, city, phone, npi in sorted(
            set(map(tuple, csv.reader(src)))
        ):
            if name == "<UNAVAIL>":
                raise ValueError("Missing pharmacy name")
            fips = postal.get((state, z))
            values = (
                tuple(pid for pid in listed.get(npi, ()) if pid in allowed[fips])
                if fips
                else ()
            )
            if values:
                matches = counties[fips]["matches"]
                group = matches.setdefault(values, len(matches))
                add("Pharmacy", state, z, name, address, city, phone, group)
            else:
                add("Pharmacy", state, z, name, address, city, phone)
    for fips, local in counties.items():
        local["matches"] = list(local["matches"])
        attach_levels(local, index[fips], levels)
        save(out / (fips + ".json"), local)
    print("Sites", sum(len(d["sites"]) for d in counties.values()), flush=True)


def doctors(community, postal, centers, out, cache):
    allowed = {}
    for path in (US / "data").glob("??.json"):
        for fips, (_, _, key) in json.loads(path.read_text()).items():
            data = json.loads((US / "data" / path.stem / (key + ".json")).read_text())
            allowed[fips] = {p["id"] for p in data["plans"]}
    for file in (US / "data").glob("??27/*.json"):
        allowed[file.stem].update(
            p["id"] + "@27" for p in json.loads(file.read_bytes())["plans"]
        )

    # Some Texas offices list hundreds of plans. Share the same county
    # roster across offices instead of retaining every repeated ID string.
    @lru_cache(maxsize=16384)
    def local_ids(fips, ids):
        return tuple(pid for pid in ids if pid in allowed[fips])

    links = {}
    for file in sorted((cache / "providers").glob("*.years.csv.gz")):
        with gzip.open(file, "rt") as f:
            for npi, z, street, *ids in csv.reader(f):
                if not ids:
                    continue
                # The extractor keeps only IDs in the address state.
                fips = postal.get((ids[0][5:7], z))
                if not fips:
                    continue
                local = local_ids(fips, tuple(ids))
                if not local:
                    continue
                key = (npi, z, street)
                previous = links.get(key)
                if previous and previous != local:
                    local = tuple(sorted(set(previous).union(local)))
                links[key] = local
    local_ids.cache_clear()
    match_groups = defaultdict(dict)
    # Group locations and specialties to avoid sending the same strings repeatedly.
    places = defaultdict(dict)
    specialties = defaultdict(dict)
    people = defaultdict(set)
    telehealth = defaultdict(set)
    with (community / "clinicians.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        reader = csv.reader(stream)
        header = next(reader)
        assert (
            header[3] == "Provider Last Name"
            and header[26] == "ZIP Code"
            and header[17] == "Telehlth"
            and header[18] == "Facility Name"
            and header[21] == "adr_ln_1"
            and header[27] == "Telephone Number"
        )
        for r in reader:
            z = r[26][:5]
            fips = postal.get((r[25], z))
            if not fips or not r[3]:
                continue
            # A practice can have several addresses within one ZIP, each with
            # different network matches. Show the address used in the join.
            loc = (r[18], r[24], z, r[27], r[21])
            place = places[fips].setdefault(loc, len(places[fips]))
            spec = specialties[fips].setdefault(r[11], len(specialties[fips]))
            values = sorted(
                {
                    pid
                    for key in street_keys(r[21])
                    for pid in links.get((r[0], z, key), ())
                }
            )
            row = (r[3], r[4], spec, place)
            if values:
                values = tuple(
                    pid for pid in values if pid in allowed[fips] and pid[5:7] == r[25]
                )
            if values:
                bucket = match_groups[fips]
                row = (*row, bucket.setdefault(values, len(bucket)))
            people[fips].add(row)
            if r[17] == "Y":
                telehealth[fips].add(row)
    print("Clinician listings", sum(map(len, people.values())), flush=True)
    for fips in sorted(set(postal.values())):
        rows = sorted(people[fips])
        groups = defaultdict(list)
        for row in rows:
            key = (
                "all"
                if len(rows) < 9000
                else (row[0][0] if "A" <= row[0][0] <= "Z" else "other")
            )
            # Append only affirmative evidence, after deduplicating the CMS rows.
            # A null directory group means there is no verified plan match.
            if row in telehealth[fips]:
                row = (*row[:4], row[4] if len(row) > 4 else None, 1)
            groups[key].append(row)
        folder = out / fips
        save(
            folder / "index.json",
            {
                "matches": list(match_groups[fips]),
                "places": list(places[fips]),
                # Some clinician ZIPs have no pharmacy or hospital marker.
                "points": {
                    z: centers[z] for z in sorted({place[2] for place in places[fips]})
                },
                "specialties": list(specialties[fips]),
                "groups": list(groups),
                "count": len(rows),
            },
        )
        for key, group in groups.items():
            save(folder / (key + ".json"), group)
        # When a county crosses the split threshold, retire the old generated
        # chunks only after the new directory has been written.
        for file in folder.glob("*.json"):
            if re.fullmatch(r"all|other|[A-Z]", file.stem) and file.stem not in groups:
                file.unlink()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    ap.add_argument("community", type=Path)
    ap.add_argument("--raw", type=Path, default=RAW)
    ap.add_argument("--out", type=Path, default=US / "places")
    ap.add_argument("--extract", action="store_true")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--skip-doctors", action="store_true")
    mode.add_argument("--only-doctors", action="store_true")
    ap.add_argument("--state", help="Only rebuild places in one state")
    args = ap.parse_args()
    index = {
        f: p.stem
        for p in (US / "data").glob("??.json")
        if not args.state or args.state == p.stem
        for f in json.loads(p.read_text())
    }
    if not index:
        ap.error("Unknown state")
    postal, centers = zip_info(args.cache, args.raw, index)
    if args.extract:
        pharmacies(args.raw / "nppes/nppes.zip", args.cache / "pharmacies.csv")
    if not args.only_doctors:
        locations(
            args.cache, args.community, args.raw, index, postal, centers, args.out
        )
    if not args.skip_doctors:
        doctors(args.community, postal, centers, args.out, args.cache)
        for fips in set(index) - set(postal.values()):
            save(
                args.out / fips / "index.json",
                {
                    "matches": [],
                    "places": [],
                    "points": {},
                    "specialties": [],
                    "groups": [],
                    "count": 0,
                },
            )
