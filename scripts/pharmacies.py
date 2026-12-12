"""Join CHPW directory pages with Ambetter's plan-specific facility listings."""

import json
import re
import sys
from pathlib import Path

import ijson

from chpw_pharmacies import extract

DATA = Path(__file__).resolve().parents[1] / "site/data"


def facilities(path, plans, zips):
    with path.open("rb") as src:
        for record in ijson.items(src, "item"):
            if "PHARMACY" not in (record.get("facility_type") or []):
                continue
            if record["facility_name"].upper() in {"KING COUNTY JAIL", "MALENG REGIONAL JUSTICE CENTER"}:
                continue
            for address in record["addresses"]:
                zip5 = address["zip"][:5]
                if address["state"] != "WA" or zip5 not in zips:
                    continue
                listed = sorted(
                    f"{y}:{plan['plan_id']}"
                    for plan in record["plans"]
                    for y in plan["years"]
                    if (str(y), plan["plan_id"]) in plans
                )
                if not listed:
                    continue
                street = " ".join(filter(None, (address["address"], address.get("address_2"))))
                yield {
                    "name": record["facility_name"].upper(),
                    "street": street.upper(), "city": address["city"].upper(), "zip": zip5,
                    "phone": re.sub(r"\D", "", address.get("phone") or ""),
                    "npi": record["npi"], "plans": listed, "date": record["last_updated_on"],
                }


def ambetter(folder):
    plans = {
        (year, plan["id"])
        for year, book in json.loads((DATA / "plans.json").read_text()).items()
        for plan in book["plans"] if plan["carrier"] == "ambetter"
    }
    zips = json.loads((DATA / "zips.json").read_text())
    urls = json.loads((folder / "index.json").read_text())["provider_urls"]
    files = [folder / Path(url).name for url in urls if "/provider_facility_" in url]
    if not files:
        raise ValueError("Missing Ambetter facility files")
    for path in files:
        yield from facilities(path, plans, zips)


# Current Kaiser facility pages confirm locations, not year-specific plan participation.
KAISER = [
    ("CAPITOL HILL", "125 16TH AVE E", "SEATTLE", "98112", "capitol-hill-south-building-338951", 180257),
    ("NORTHGATE", "9800 4TH AVE NE", "SEATTLE", "98115", "northgate-medical-center-338983", 180447),
    ("RAINIER", "5316 RAINIER AVE S", "SEATTLE", "98118", "rainier-medical-center-338999", 180577),
    ("FEDERAL WAY", "301 SOUTH 320TH ST", "FEDERAL WAY", "98003", "federal-way-medical-center-338965", 180385),
    ("KENT", "26004 104TH AVE SE", "KENT", "98030", "kent-medical-center-338971", 180399),
    ("NORTHSHORE", "11913 NE 195TH ST", "BOTHELL", "98011", "northshore-medical-center-338987", 180467),
    ("BELLEVUE", "11511 NE 10TH ST", "BELLEVUE", "98004", "bellevue-medical-center-338927", 180083),
    ("BURIEN", "140 SW 146TH ST", "BURIEN", "98166", "burien-medical-center-338931", 180129),
    ("RENTON", "275 BRONSON WY NE", "RENTON", "98056", "renton-medical-center-339005", 180609),
    ("FACTORIA", "13451 SE 36TH ST", "BELLEVUE", "98006", "factoria-medical-center-338961", 180369),
]


def street_key(street):
    # Keep directional prefixes and the street name, ignoring suites and suffixes.
    parts = street.split()
    directions = {"SOUTH": "S", "NORTHEAST": "NE", "NORTH": "N", "WEST": "W", "EAST": "E"}
    parts[1] = directions.get(parts[1], parts[1])
    return tuple(parts[:3] if parts[1] in {"S", "W", "E", "N", "NE", "NW", "SE", "SW"} else parts[:2])


def build(chpw, records):
    rows = {}
    for name, street, city, zipcode, page, ninety, phone in chpw:
        row = rows.setdefault((name, street, zipcode), dict(
            name=name, street=street, city=city, zip=zipcode, page=page, ninety=ninety, phones=set()
        ))
        row["phones"].add(phone)

    # Collapse duplicate renderings of an NPI at the same street address.
    unique = {}
    for record in records:
        key = record["npi"], record["zip"], street_key(record["street"])
        old = unique.get(key)
        if old:
            if old["plans"] != record["plans"] or old["date"] != record["date"]:
                raise ValueError(f"Conflicting listings for {key}")
            if len(old["street"]) <= len(record["street"]):
                continue
        unique[key] = record
    groups = []
    dates = set()
    for p in sorted(unique.values(), key=lambda p: p["npi"]):
        dates.add(p["date"])
        if p["plans"] not in groups:
            groups.append(p["plans"])
        # A chain may share one phone number across many branches.
        matches = [
            r for r in rows.values() if r["zip"] == p["zip"]
            and ("LTC" in p["name"].split()) == ("LTC" in r["name"].split())
            and ((r["name"], r["street"]) == (p["name"], p["street"])
                 or (p["phone"] in r.get("phones", ()) and street_key(r["street"]) == street_key(p["street"])))
        ]
        if len(matches) == 1:
            row = matches[0]
            if p["name"] != row["name"]:
                row["alias"] = p["name"]
        else:
            row = rows[(p["npi"], p["zip"], p["street"])] = {k: p[k] for k in ("name", "street", "city", "zip")}
        network = groups.index(p["plans"])
        if "npi" in row:
            if row["network"] != network:
                raise ValueError(f"Conflicting plan sets at {p['street']}")
            row["npi"] += ", " + p["npi"]
        else:
            row.update(npi=p["npi"], network=network)

    for branch, street, city, zipcode, facility, department in KAISER:
        matches = [
            r for r in rows.values() if r["name"].startswith("KAISER")
            and (branch in r["name"] or branch == "CAPITOL HILL" and "CENTRAL SOUTH" in r["name"])
            and r["zip"] == zipcode and street_key(r["street"]) == street_key(street)
        ]
        if len(matches) == 1:
            row = matches[0]
            row["alias"] = row["name"]
            row["name"] = f"KAISER {branch} PHARMACY"
        else:
            row = rows[branch] = dict(name=f"KAISER {branch} PHARMACY", street=street, city=city, zip=zipcode)
        row["kaiser"] = f"https://healthy.kaiserpermanente.org/washington/facilities/{facility}/departments/pharmacy-dlp-{department}"

    for row in rows.values():
        row.pop("phones", None)
    if len({(r["name"], r["street"], r["zip"]) for r in rows.values()}) != len(rows):
        raise ValueError("Duplicate store keys. Review the directory changes.")
    if len(dates) != 1:
        raise ValueError(f"Check Ambetter snapshot dates: {dates}")
    return dict(updated=dates.pop(), networks=groups, rows=sorted(rows.values(), key=lambda r: (r["name"], r["street"])))


if __name__ == "__main__":
    chpw = extract(sys.argv[1], phones=True)
    if chpw != extract(sys.argv[2], phones=True):
        raise ValueError("Separate the CHPW directories by year before rebuilding.")
    data = build(chpw, ambetter(Path(sys.argv[3])))
    print(json.dumps(data, separators=(",", ":")))
