"""Publish locally searchable facility networks by county, plan and year."""

import argparse
import gzip
import json
import re
from collections import defaultdict
from pathlib import Path

import ijson
from national_places import US, save, zip_info
from national_rx import filename

NC = "https://assets.bcbsnc.com/assets/cms/data/providers-"
CATEGORIES = {
    "HOSPITAL": "Hospital",
    "AMBULATORY SURGERY CENTER": "Surgery center",
    "REFERENCE LAB": "Lab",
    "RHC": "Rural health clinic",
    "FQHC": "Community health center",
    "CLINIC": "Clinic",
    "DME": "Medical equipment",
    "ANCILLARY": "Ancillary services",
    "ANCILLARY PROVIDERS": "Ancillary services",
}


def inputs(cache):
    for n in (1, 2):
        yield filename(cache / "providers", NC + str(n) + ".json")
    for url in (
        Path(__file__).with_name("national_pharmacies.txt").read_text().splitlines()
    ):
        if url.startswith(
            "https://api.centene.com/ambetter/reference/provider_facility_"
        ):
            yield filename(cache / "networks", url)


def listings(row, postal, catalogs):
    if row.get("type") != "FACILITY" or not re.fullmatch(
        r"\d{10}", str(row.get("npi"))
    ):
        return
    kinds = {s.upper() for s in row.get("facility_type") or []}
    kind = next((label for k, label in CATEGORIES.items() if k in kinds), None)
    name = (row.get("facility_name") or "").strip()
    if not kind or not name or "PHARMACY" in kinds:
        return
    for address in row.get("addresses") or []:
        state = address.get("state")
        z = str(address.get("zip"))[:5]
        county = postal.get((state, z))
        street = " ".join(
            (address.get(k) or "").strip() for k in ("address", "address_2")
        ).strip()
        if not county or not street:
            continue
        year, ids, suffix = catalogs[county]
        matches = {
            p["plan_id"] + suffix
            for p in row.get("plans") or []
            if p.get("plan_id") in ids and year in (p.get("years") or [])
        }
        if not matches:
            continue
        city = (address.get("city") or "").strip()
        phone = re.sub(r"\D", "", str(address.get("phone") or ""))
        yield (
            county,
            (kind, name, street, city, z),
            phone if len(phone) == 10 else "",
            matches,
        )


def build(cache, raw, out):
    catalogs = {}
    states = {}
    for path in sorted((US / "data").glob("??.json")):
        current = US / "data" / (path.stem + "27")
        for county, (_, _, key) in json.loads(path.read_bytes()).items():
            file = (
                current / (county + ".json")
                if current.is_dir()
                else path.parent / path.stem / (key + ".json")
            )
            data = json.loads(file.read_bytes())
            catalogs[county] = (
                data["year"],
                {p["id"] for p in data["plans"]},
                "@27" if current.is_dir() else "",
            )
            states[county] = path.stem
    postal, centers = zip_info(cache, raw, states)
    local = defaultdict(dict)
    for file in inputs(cache):
        if not file.exists():
            file = file.with_suffix(".json.gz")
        with gzip.open(file) if file.suffix == ".gz" else file.open("rb") as stream:
            for row in ijson.items(stream, "item"):
                for county, site, phone, plans in listings(row, postal, catalogs):
                    phones, matched = local[county].setdefault(site, (set(), set()))
                    if phone:
                        phones.add(phone)
                    matched.update(plans)
    if not local:
        raise ValueError("Empty facility directories")
    for county, entries in sorted(local.items()):
        groups = {}
        sites = []
        for site, (phones, ids) in sorted(entries.items()):
            group = groups.setdefault(tuple(sorted(ids)), len(groups))
            sites.append([*site, next(iter(phones)) if len(phones) == 1 else "", group])
        save(
            out / county / "facilities.json",
            {
                "year": catalogs[county][0],
                "sites": sites,
                "matches": list(groups),
                "points": {z: centers[z] for z in sorted({s[4] for s in sites})},
            },
        )
    (out / "facilities.mjs").write_text(
        "export default new Set("
        + json.dumps(sorted(local), separators=(",", ":"))
        + ");\n"
    )
    for stale in out.glob("[0-9][0-9][0-9][0-9][0-9]/facilities.json"):
        if stale.parent.name not in local:
            stale.unlink()
    print(len(local), "counties", sum(map(len, local.values())), "facility listings")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--out", type=Path, default=US / "places")
    args = parser.parse_args()
    build(args.cache, args.raw or args.cache, args.out)
