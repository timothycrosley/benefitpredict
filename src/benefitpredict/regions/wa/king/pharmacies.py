"""Join CHPW directory pages with Ambetter's plan-specific facility listings."""

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from tempfile import TemporaryDirectory
from pathlib import Path

import httpx
import ijson

from . import chpw_pharmacies as chpw_pdf

INDEX = "https://apitest.centene.com/ambetter/reference/cms-data-index.json"
CHPW = "https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/member/directory/{}/CHPW_CS_RX011_Pharmacy_Directory.pdf"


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


def build(chpw, records, *, kaiser=KAISER):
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
        # Co-located pharmacies sometimes share a switchboard. Prefer the exact
        # store name and address over an ambiguous phone/street match.
        if len(matches) > 1:
            matches = [r for r in matches if (r["name"], r["street"]) == (p["name"], p["street"])]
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

    for branch, street, city, zipcode, facility, department in kaiser:
        matches = [
            r for r in rows.values() if r["name"].startswith("KAISER")
            and not re.search(r"\b(?:ONCOLOGY|INFUSION|IP)\b", r["name"])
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


def download(client, url, dest):
    for attempt in range(3):
        try:
            with client.stream("GET", url) as response:
                response.raise_for_status()
                with dest.open("wb") as out:
                    for chunk in response.iter_bytes():
                        out.write(chunk)
            return
        except httpx.HTTPError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def collect(client, folder, data, log):
    books = json.loads((data / "plans.json").read_text())
    plans = {(year, p["id"]) for year, book in books.items() for p in book["plans"] if p["carrier"] == "ambetter"}
    zips = json.loads((data / "zips.json").read_text())
    dates = {}
    chpw = None
    for year in ("2026", "2027"):
        pdf = folder / f"{year}.pdf"
        download(client, CHPW.format(year), pdf)
        dates[year] = chpw_pdf.updated(pdf)
        rows = chpw_pdf.extract(pdf)
        if chpw is not None and rows != chpw:
            raise ValueError("CHPW locations differ. Review and split the shared directory by year.")
        chpw = rows

    urls = facility_urls(client, folder)

    def read_file(url):
        source = folder / Path(url).name
        download(client, url, source)
        result = list(facilities(source, plans, zips))
        source.unlink()
        return result

    records = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i, batch in enumerate(pool.map(read_file, urls), 1):
            records.extend(batch)
            log(f"Ambetter facility files {i}/{len(urls)}")
    snapshot = build(chpw, records)
    if {key for group in snapshot["networks"] for key in group} != {f"{y}:{p}" for y, p in plans}:
        raise ValueError("Missing Ambetter plan listings")
    snapshot.update(chpwUpdated=dates, facilityFiles=len(urls))
    return snapshot


def refresh(site: Path, log=print):
    """Replace the local snapshot only after every directory has passed validation."""
    data = site / "data"
    target = data / "pharmacies.json"
    with TemporaryDirectory() as tmp, httpx.Client(timeout=120, follow_redirects=True) as client:
        folder = Path(tmp)
        snapshot = collect(client, folder, data, log)
        previous = json.loads(target.read_text()) if target.exists() else {}
        for key in ("page", "npi"):
            before = sum(key in row for row in previous.get("rows", []))
            after = sum(key in row for row in snapshot["rows"])
            if not after or after < before * 0.9:
                raise ValueError(f"Review pharmacy count change for {key}: {before} to {after}")
        if snapshot["facilityFiles"] < previous.get("facilityFiles", 0):
            raise ValueError("Ambetter index has fewer files. Check for missing data.")
        current = {"Ambetter": snapshot["updated"], **snapshot["chpwUpdated"]}
        old = {"Ambetter": previous.get("updated"), **previous.get("chpwUpdated", {})}
        for source, value in current.items():
            updated = date.fromisoformat(value)
            if old.get(source) and updated < date.fromisoformat(old[source]):
                raise ValueError(f"Directory date regressed for {source} to {value}")
    with TemporaryDirectory(dir=data) as tmp:
        staged = Path(tmp) / target.name
        staged.write_text(json.dumps(snapshot, separators=(",", ":")) + "\n")
        staged.replace(target)
    log(f"Saved {len(snapshot['rows'])} pharmacy locations to {target}")


def facility_urls(client, folder):
    index = folder / "index.json"
    download(client, INDEX, index)
    urls = [u for u in json.loads(index.read_text())["provider_urls"] if "/provider_facility_" in u]
    if not urls or len(urls) != len(set(urls)) or any(
        not re.fullmatch(r"https://api\.centene\.com/ambetter/reference/provider_facility_[\w-]+\.json", u)
        for u in urls
    ):
        raise ValueError("Review changed Ambetter facility index")
    return urls
