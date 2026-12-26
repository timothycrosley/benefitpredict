"""Review issuer directory and bounded public Ohio hospital disclosure headers offline."""

import csv
import json
import re
from collections import defaultdict
from pathlib import Path

import duckdb
import ijson

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

CACHE = ROOT / "raw/national-coverage/oh-antidote-sopnt2x4"
DIRECTORY = Path(
    "/home/timothycrosley/.cache/benefitpredict/national-20261212/providers/beed58f1fa57c62eb676.json"
)
OFFERS = (
    ROOT
    / "staging/national-coverage/federal-individual-ll0xul8d/OH/OH/individual.parquet"
)
REG = ROOT / "staging/national-providers-20261220/registry.parquet"


def standard(address):
    lookup = {
        "EAST": "E",
        "NORTH": "N",
        "BOULEVARD": "BLVD",
        "ROAD": "RD",
        "STREET": "ST",
    }
    return " ".join(lookup.get(w, w) for w in re.findall(r"[A-Z0-9]+", address.upper()))


def check_site(data):
    rows = csv.reader(data.decode("utf-8-sig", errors="replace").splitlines())
    fields = next(rows)
    header = dict(zip(fields, next(rows)))
    require(
        header["last_updated_on"] == "2026-07-14" and header["version"] == "3.0.0",
        "Wrong vintage",
    )
    if any(
        "|" in header[k] for k in ("type_2_npi", "location_name", "hospital_address")
    ):
        return None
    return header["type_2_npi"], header["location_name"], header["hospital_address"]


def directory_plans(row, site, city, postal):
    name, address = site
    if row["last_updated_on"] != "2026-11-25" or standard(
        row["facility_name"]
    ) != standard(name):
        return set()
    if not any(
        a["state"] == "OH"
        and a["city"].upper() == city.upper()
        and a["zip"][:5] == postal
        and standard(a["address"] + " " + city + " OH " + postal) == standard(address)
        for a in row["addresses"]
    ):
        return set()
    tiers = defaultdict(set)
    for p in row["plans"]:
        if p["plan_id_type"] == "HIOS-PLAN-ID" and 2027 in p["years"]:
            tiers[p["plan_id"]].add(p["network_tier"])
    return {k for k, v in tiers.items() if v == {"TIERONE"}}


def audit():
    manifest = CACHE / "receipts.jsonl"
    for file, sha in (
        (manifest, "07ef88194e2255585f98c5bd0db512b2aedfa4ddf88118015e08b5d038bc3d55"),
        (DIRECTORY, "b92e09329856a93e4ccb535ba762151fe03379594a62d4a1edf890be5956d33c"),
        (REG, "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a"),
        (OFFERS, "484a7ccc4f1aafa9b4f346632c945abb6938ad23218c19a37c30438350093621"),
    ):
        require(hashfile(file) == sha, "Evidence changed")
    records = list(map(json.loads, manifest.read_text().splitlines()))
    first = records[0]
    require(
        first["url"] == "https://www.uhhospitals.org/cms-hpt.txt"
        and first["status"] == 200
        and hashfile(CACHE / "hpt.txt") == first["sha"],
        "HPT index",
    )
    urls = set(re.findall(r"mrf-url: (https://\S+)", (CACHE / "hpt.txt").read_text()))
    sites = {}
    inspected = set()
    for r in records[1:]:
        path = CACHE / r["name"]
        require(
            hashfile(path) == r["sha"] and r["status"] == 206 and r["url"] in urls,
            "Unlisted file",
        )
        data = path.read_bytes()
        require(b"antidote" not in data.lower(), "Review potential payer label")
        if r["range"].startswith("bytes 0-"):
            inspected.add(r["url"])
            row = check_site(data)
            if row:
                npi, name, address = row
                require(
                    npi not in sites and "-" + npi + "_" in r["url"], "Ambiguous site"
                )
                sites[npi] = (name, address)
    require(inspected == urls and len(urls) == 13, "Unreviewed headers")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "300MB", "max_temp_directory_size": "0GB"}
    ) as db:
        registry = {
            n: (c, city, zip5)
            for n, c, city, zip5 in db.execute(
                "select npi,county,city,postal from read_parquet(?) where kind='2' and state='OH' and county is not null and npi in (from unnest(?))",
                [str(REG), list(sites)],
            ).fetchall()
        }
        offers = set(
            db.execute(
                "select distinct plan_id,county from read_parquet(?) where plan_id like '31981OH001%' and year=2027",
                [str(OFFERS)],
            ).fetchall()
        )
    matches = set()
    with DIRECTORY.open("rb") as f:
        for r in ijson.items(f, "item"):
            n = str(r["npi"])
            if n not in registry or r["type"] != "FACILITY":
                continue
            county, city, postal = registry[n]
            for pid in directory_plans(r, sites[n], city, postal):
                if (pid, county) in offers:
                    matches.add((pid, county, n))
    return {
        "header_urls": len(urls),
        "single_site": len(sites),
        "matched_sites": len({m[2] for m in matches}),
        "plan_counties": len({m[:2] for m in matches}),
        "site_observations": len(matches),
        "prices": 0,
        "hold": "No Antidote label in sampled ranges. Partial files cannot rule out coverage.",
    }


if __name__ == "__main__":
    print(json.dumps(audit()))
