"""County directories for the 2027 Ambetter cost comparisons in Illinois and Kentucky."""

import argparse
import gzip
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from itertools import repeat
from pathlib import Path

import ijson

if __package__:
    from .national_il_ambetter import HASHES as IL
    from .national_kentucky import HASHES as KY
else:
    from national_il_ambetter import HASHES as IL
    from national_kentucky import HASHES as KY

ROOT = Path(__file__).resolve().parents[1] / "site/us"
PRODUCTS = {
    key: frozenset(pid.split("-")[0] for pid in roster)
    for key, roster in (("IL", IL), ("KY", KY))
}
LABELS = {
    "PHARMACY": "Pharmacy",
    "RHC": "Rural health clinic",
    "FQHC": "Community health center",
    "HOSPITAL": "Hospital",
    "CLINIC": "Clinic",
    "DME": "Medical equipment",
    "ANCILLARY": "Ancillary services",
    "LAB": "Lab",
    "URGENT CARE": "Urgent care",
    "AMBULATORY SURGERY CENTER": "Surgery center",
}


def service_areas():
    il = json.loads((ROOT / "standards/IL2027.json").read_bytes())["counties"]
    ky = json.loads((ROOT / "premiums/KY2027.json").read_bytes())["counties"]
    return {f: "IL" for f, a in il.items() if a["ambetter"]} | {
        f: "KY"
        for f, a in ky.items()
        if any(c["name"].startswith("Ambetter") for c in a["carriers"])
    }


SOURCE = "https://api.centene.com/ambetter/reference/cms-data-index.json"


def inputs(cache, index):
    remaining = set(json.loads(index.read_bytes())["provider_urls"])
    for script, folder, kind in [
        ("national_clinicians", "providers", "individual"),
        ("national_pharmacies", "networks", "facility"),
    ]:
        urls = Path(__file__).with_name(script + ".txt").read_text().splitlines()
        reviewed = {
            s
            for s in urls
            if s.startswith(
                "https://api.centene.com/ambetter/reference/provider_" + kind + "_"
            )
        }
        if not reviewed <= remaining:
            raise ValueError(
                "Ambetter removed provider files. Review directory sources."
            )
        remaining -= reviewed
        files = {s.rsplit("/", 1)[-1] for s in reviewed}
        if len(files) != 64:
            raise ValueError("Review the Ambetter provider file roster")
        for name in sorted(files):
            path = cache / folder / name
            if not path.is_file():
                path = path.with_suffix(".json.gz")
            if not path.is_file():
                raise FileNotFoundError(path)
            yield path
    if remaining:
        raise ValueError("Review new Ambetter directory files")


def clean(value):
    return " ".join(str(value or "").split())


def locations(record, postal, counts):
    npi = clean(record.get("npi"))
    if not re.fullmatch(r"\d{10}", npi):
        return
    for address in record.get("addresses") or []:
        state = address.get("state")
        zipcode = clean(address.get("zip"))[:5]
        fips = postal.get((state, zipcode))
        if not fips:
            continue
        street = clean(address.get("address"))
        if not street:
            continue
        ids = {
            p["plan_id"]
            for p in record.get("plans") or []
            if p.get("plan_id") in PRODUCTS[state]
            and p.get("plan_id_type") == "HIOS-PLAN-ID"
            and "2027" in map(str, p.get("years") or [])
        }
        if not ids:
            continue
        kind = record.get("type")
        types = {clean(k).upper() for k in record.get("facility_type") or []}
        counts[(state, kind, len(ids), ",".join(sorted(types)))] += 1
        # This lookup promises a match to every design, including versions
        # bundled with dental. A partial match must never be generalized.
        if ids != PRODUCTS[state]:
            continue
        category = next((label for key, label in LABELS.items() if key in types), None)
        if kind == "INDIVIDUAL":
            person = record.get("name") or {}
            if not person.get("last"):
                continue
            name = clean(
                " ".join(clean(person.get(k)) for k in ("first", "middle", "last"))
            )
            specialty = ", ".join(sorted(set(record.get("specialty") or [])))
            category = "Clinician"
        elif kind == "GROUP":
            category = "Practice group"
            name = clean(record.get("group_name"))
            specialty = ""
        elif kind == "FACILITY" and category:
            name = clean(record.get("facility_name"))
            specialty = ""
        else:
            continue
        if not name:
            continue
        updated = date.fromisoformat(record["last_updated_on"]).isoformat()
        phone = re.sub(r"\D", "", clean(address.get("phone")))
        location = (
            clean(street + " " + clean(address.get("address_2"))),
            clean(address.get("city")),
            zipcode,
            phone if len(phone) == 10 else "",
        )
        status = (
            {"accepting": 1, "not accepting": -1, "accepting in some locations": 2}.get(
                record.get("accepting"), 0
            )
            if kind == "INDIVIDUAL"
            else 0
        )
        yield fips, (category, name, specialty, location, npi), (updated, status)


def scan(path, postal):
    rows = []
    counts = Counter()
    with gzip.open(path) if path.suffix == ".gz" else path.open("rb") as stream:
        for record in ijson.items(stream, "item"):
            rows.extend(locations(record, postal, counts))
    return rows, counts


def pack(records):
    sites = {}
    categories = {}
    dates = {}
    rows = []
    for key, (updated, status) in sorted(records.items()):
        category, name, specialty, location, npi = key
        rows.append(
            [
                categories.setdefault((category, specialty), len(categories)),
                name,
                sites.setdefault(location, len(sites)),
                npi,
                dates.setdefault(updated, len(dates)),
            ]
        )
        if status:
            rows[-1].append(status)
    return {
        "categories": list(categories),
        "sites": list(sites),
        "dates": list(dates),
        "rows": rows,
    }


def build(cache, raw, out, workers, source):
    from national_places import save, zip_info

    areas = service_areas()
    # Resolve split ZIPs over the full state before filtering served counties.
    index = {
        f: s
        for s in PRODUCTS
        for f in json.loads((ROOT / "data" / (s + ".json")).read_bytes())
    }
    postal, _ = zip_info(cache, raw, index)
    postal = {k: f for k, f in postal.items() if f in areas}
    counts = Counter()
    by_county = defaultdict(dict)
    files = list(inputs(cache, source))
    with ProcessPoolExecutor(workers) as pool:
        for i, (rows, stats) in enumerate(pool.map(scan, files, repeat(postal)), 1):
            counts.update(stats)
            for f, key, (updated, status) in rows:
                prior, accepting = by_county[f].get(key, ("", 0))
                if updated > prior:
                    by_county[f][key] = (updated, status)
                elif updated == prior and status != accepting:
                    by_county[f][key] = (updated, 0)
            if i % 16 == 0:
                print("Read", i, "of", len(files), flush=True)
    partial = {key: n for key, n in counts.items() if key[2] != len(PRODUCTS[key[0]])}
    if partial:
        raise ValueError(
            f"Review plan-specific Ambetter differences before publishing: {partial}"
        )
    if set(by_county) != areas.keys():
        raise ValueError("Missing 2027 network listings in participating counties")
    out.mkdir(exist_ok=True, parents=True)
    for f in sorted(areas):
        save(out / (f + ".json"), pack(by_county[f]))
    (out / "counties.mjs").write_text(
        "export default new Set(" + json.dumps(sorted(areas)) + ");\n"
    )
    print("Locations", sum(map(len, by_county.values())))


if __name__ == "__main__":
    from national_sbc import fetch

    parser = argparse.ArgumentParser()
    parser.add_argument("--index", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "standards/ambetter-network")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    build(
        args.cache,
        args.raw or args.cache,
        args.out,
        args.workers,
        args.index or fetch(args.cache / "ambetter-directory.json", SOURCE),
    )
