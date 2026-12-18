"""Build county-specific Washington pharmacy directories from public plan sources."""

import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from benefitpredict.regions.wa import wa_data_root
from benefitpredict.regions.wa.king import chpw_pharmacies, pharmacies
from benefitpredict.regions.wa.state_filings import COUNTIES

if __package__:
    from .finder_matches import compile_matches, normalize
    from .wa_pages import slug
else:
    from finder_matches import compile_matches, normalize
    from wa_pages import slug

WA = wa_data_root()
WELLPOINT = "https://file.wellpoint.com/Base_West_Pharmacy_Nationwide_West_Region.pdf"
CENSUS = "https://geocoding.geo.census.gov/geocoder/geographies/addressbatch"
# Washington state FIPS 53 has 39 counties numbered 001 to 077 in alphabetical order.
FIPS = {f"{2 * i + 1:03d}": county for i, county in enumerate(sorted(COUNTIES))}
ZIPS = {str(i) for i in range(98000, 100000)}


# Public retail department pages reviewed 2026-12-12. These establish locations
# only. No Medicare directories or Kaiser Northwest assumptions are used.
KAISER = [
    ("EVERETT", "2929 PINE ST", "EVERETT", "98201", "everett-medical-center-338959", 180341),
    ("LYNNWOOD", "20200 54TH AVE W", "LYNNWOOD", "98036", "lynnwood-medical-center-338977", 180427),
    ("BELLINGHAM", "189 TELEGRAPH RD", "BELLINGHAM", "98226", "bellingham-pharmacy-339987", 182609),
    ("OLYMPIA", "700 LILLY RD NE", "OLYMPIA", "98506", "olympia-medical-center-338989", 180515),
    ("STEELE STREET", "9505 S STEELE ST", "TACOMA", "98444", "steele-street-medical-center-339023", 180731),
    ("TACOMA", "209 MARTIN LUTHER KING JR WAY", "TACOMA", "98405", "tacoma-medical-center-339021", 219843),
    ("PUYALLUP", "1007 39TH AVE SE", "PUYALLUP", "98374", "Puyallup-Medical-Center-338995", 180563),
    ("SILVERDALE", "10452 SILVERDALE WAY NW", "SILVERDALE", "98383", "silverdale-medical-center-339013", 180659),
    ("PORT ORCHARD", "1400 POTTERY AVE", "PORT ORCHARD", "98366", "port-orchard-medical-center-338991", 180539),
    ("LIDGERWOOD", "6002 N LIDGERWOOD ST", "SPOKANE", "99208", "lidgerwood-medical-center-338973", 180409),
    ("RIVERFRONT", "322 W NORTH RIVER DR", "SPOKANE", "99201", "riverfront-medical-center-339007", 180633),
    ("SOUTH HILL", "4102 S REGAL ST STE 101", "SPOKANE", "99223", "south-hill-medical-center-spokane-339019", 180671),
    ("VERADALE", "14402 E SPRAGUE AVE", "SPOKANE VALLEY", "99216", "veradale-medical-center-spokane-339029", 180747),
]


def read_chpw(pdf):
    """Read three columns in print order, even when a listing crosses a page."""
    columns = []
    for x in (35, 223, 411):
        text = subprocess.check_output(
            ["pdftotext", "-layout", "-x", str(x), "-y", "30", "-W", "188", "-H", "718", pdf, "-"],
            text=True,
        )
        columns.append(text.split("\f"))
    counties = {f"{name.upper()} COUNTY": name for name in COUNTIES}
    rows = defaultdict(list)
    pending = []
    county = None
    for page, parts in enumerate(zip(*columns, strict=True), 1):
        if page < 15:
            continue
        if county == "Yakima" and not any(", WA " in part for part in parts):
            break
        for part in parts:
            for line in map(str.strip, part.splitlines()):
                if line == "Participating Pharmacies":
                    continue
                if line in counties:
                    county = counties[line]
                    pending = []
                elif line and county:
                    if re.fullmatch(r"\(\d{3}\)\d{3}-\d{4}", line):
                        if ", WA " not in pending[-1]:
                            pending[-2:] = [" ".join(pending[-2:])]
                        city, zipcode = pending.pop().split(", WA ")
                        if pending[0] == city:
                            pending.pop(0)
                        street = next((i for i, value in enumerate(pending) if i and re.match(r"^(?:\d+\w*|HIGHWAY|BLDG) ", value)), None)
                        if not street or not re.fullmatch(r"9[89]\d{3}", zipcode):
                            raise ValueError((page, pending, city, zipcode))
                        name = " ".join(pending[:street]).rstrip(" *")
                        address = " ".join(pending[street:])
                        rows[county].append((name, address, city, zipcode, page, pending[street - 1].endswith("*"),
                                             re.sub(r"\D", "", line)))
                        pending = []
                    else:
                        pending.append(line)
    if len(rows) < 38 or pending or sum(map(len, rows.values())) < 800:
        raise ValueError("Review CHPW layout or county coverage")
    return dict(rows)


def read_books(folder, client):
    directories, dates = [], {}
    for year in ("2026", "2027"):
        pdf = folder / f"{year}.pdf"
        if not pdf.exists():
            pharmacies.download(client, pharmacies.CHPW.format(year), pdf)
        directories.append(read_chpw(pdf))
        dates[year] = chpw_pharmacies.updated(pdf)
    if directories[0] != directories[1]:
        raise ValueError("CHPW directories no longer identical. Split store and page evidence by year.")
    return directories[0], dates


def ambetter(folder, client):
    plans = set()
    for county in COUNTIES:
        books = json.loads((WA / slug(county) / "data/plans.json").read_text())
        for year, book in books.items():
            plans.update((year, p["id"]) for p in book["plans"] if p["carrier"] == "ambetter")
    urls = pharmacies.facility_urls(client, folder)

    def read_file(url):
        path = folder / Path(url).name
        # Cache only WA pharmacy records, never the full national data.
        filtered = path.with_suffix(".wa.json")
        if not filtered.exists():
            pharmacies.download(client, url, path)
            records = list(pharmacies.facilities(path, plans, ZIPS))
            filtered.write_text(json.dumps(records))
            path.unlink()
        return json.loads(filtered.read_text())

    records = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i, rows in enumerate(pool.map(read_file, urls), 1):
            records.extend(rows)
            print(f"WA Ambetter {i}/{len(urls)}", flush=True)
    if {p for r in records for p in r["plans"]} != {f"{y}:{p}" for y, p in plans}:
        raise ValueError("Review missing Ambetter plan IDs")
    return records, len(urls)


def point(coords):
    x, y = map(float, coords)
    if not (-124.95 <= x <= -116.8 and 45.4 <= y <= 49.1):
        raise ValueError(f"Review WA coordinates: {coords}")
    return [round(x, 6), round(y, 6)]


def parse_census(text, addresses):
    seen, result = set(), {}
    for row in csv.reader(io.StringIO(text)):
        uid, _, status = row[:3]
        if uid in seen or uid not in addresses:
            raise ValueError("Unexpected Census record")
        seen.add(uid)
        if status != "Match":
            continue
        street, _, zipcode = addresses[uid]
        quality, matched, coords = row[3:6]
        if not matched.endswith(", WA, " + zipcode) or row[8] != "53":
            continue
        base = re.split(r" (?:STE |SUITE |BLDG |#)", street.upper())[0]
        if quality == "Exact" or matched.split(",")[0] == base.replace("STATE ROUTE ", "STATE RTE "):
            result[uid] = (FIPS[row[9]], point(coords.split(",")))
    if seen != addresses.keys():
        raise ValueError("Incomplete Census batch")
    return result


def geocode(folder, addresses):
    # Only public pharmacy addresses, no names, plan information or visitor data.
    output = io.StringIO()
    writer = csv.writer(output)
    for uid, (street, city, zipcode) in addresses.items():
        writer.writerow([uid, street, city, "WA", zipcode])
    data = output.getvalue().encode()
    cached = folder / (hashlib.sha256(data).hexdigest() + ".csv")
    if not cached.exists():
        response = httpx.post(CENSUS, data={"benchmark": "Public_AR_Current", "vintage": "Current_Current"},
                              files={"addressFile": ("addresses.csv", data, "text/csv")}, timeout=180)
        response.raise_for_status()
        cached.write_bytes(response.content)
    return parse_census(cached.read_text(), addresses)


def key(store):
    return "|".join(store[k] for k in ("name", "street", "zip"))


def add_regence_stores(folder, rows, primary, centers):
    """Include finder-only stores without creating plan-year network evidence."""
    pins = defaultdict(set)
    known = {npi for store in rows for npi in store.get("npi", "").split(", ")}
    addresses = {(s["zip"], normalize(s["street"])) for s in rows}
    for path in sorted(folder.glob("reg-*.json")):
        for item in json.loads(path.read_text()):
            address = item["address"]
            zipcode, street = address["postalCode"][:5], address["line"][0].upper()
            if address["state"] != "WA" or primary.get(zipcode) in {None, "King"}:
                continue
            # Some finder coordinates are hundreds of miles from the named store.
            # Only use a unique full-address match near the store ZIP's center.
            center = centers.get(zipcode)
            if center and item.get("longitude") and item.get("latitude"):
                x, y = map(float, (item["longitude"], item["latitude"]))
                if abs(center[0] - y) < 0.25 and abs(center[1] - x) < 0.35:
                    pins[(zipcode, normalize(street))].add((x, y))
            if (item["id"] in known or "retail" not in item["pharmacyTypes"]
                    or (zipcode, normalize(street)) in addresses):
                continue
            rows.append(dict(name=item["name"].upper(), zip=zipcode, street=street,
                             city=address["city"].upper(), npi=item["id"]))
            known.add(item["id"])
            addresses.add((zipcode, normalize(street)))
    return {k: point(next(iter(v))) for k, v in pins.items() if len(v) == 1}


def split(rows, counties, census, primary, shared, pins):
    local = {name: [] for name in COUNTIES if name != "King"}
    # A retail desk and long-term care desk can share an address. Share only
    # the physical county, never the directory page or plan evidence.
    at_address = defaultdict(set)
    for store in rows:
        if key(store) in counties:
            at_address[(store["street"], store["zip"])].add(counties[key(store)])
    for i, store in enumerate(rows):
        geocounty, coords = census.get(str(i), (None, None))
        # Regence lists the unit as 5919F. Census geography of this point
        # confirms Stevens (53065), despite the Spokane-dominant postal ZIP.
        if (store.get("npi") == "1669033288" and store["street"] == "5919 HIGHWAY 291 F"
                and store["zip"] == "99026" and not geocounty
                and pins.get(("99026", "5919FHIGHWAY291")) == [-117.562828, 47.810763]):
            geocounty, coords = "Stevens", pins[("99026", "5919FHIGHWAY291")]
        coords = coords or pins.get((store["zip"], normalize(store["street"])))
        if coords:
            store["point"] = coords
        county = geocounty or counties.get(key(store))
        colocated = at_address[(store["street"], store["zip"])]
        if not county and len(colocated) == 1:
            county = next(iter(colocated))
        if not county:
            county = primary.get(store["zip"])
            if store["zip"] in shared:
                store["zipApproximation"] = True
        if not county:
            raise ValueError(f"Review unknown ZIP {key(store)}")
        if county != "King":
            local[county].append(store)
    return local


def validate_searches(folder, zips):
    # A successful autocomplete response can still select a different city.
    optum = set()
    for path in folder.glob("uhc-*.json"):
        requested = path.stem.split("-")[1]
        if any(r["zip"][:5] == requested for r in json.loads(path.read_text())):
            optum.add(requested)
    bridge = sum(any(row["address"]["stateProvinceCode"] == "WA"
                     for row in json.loads(path.read_text())["data"]["pharmacy"])
                 for path in folder.glob("bridge-*.json"))
    regence = sum((folder / f"reg-{z}.json").exists() for z in zips)
    if regence < 0.9 * len(zips) or len(optum) < 17 or bridge < 22:
        raise ValueError(f"Review incomplete finder searches: Regence {regence}, Optum {len(optum)}, BridgeSpan {bridge}")


def collect_finders(folder, directory):
    if not (folder / "checked").exists():
        # The directory has no Wahkiakum stores. Also search Cathlamet explicitly.
        zips = {row[3] for county, rows in directory.items() if county != "King" for row in rows}
        zipfile = folder / "search.json"
        zipfile.write_text(json.dumps(sorted(zips | {"98612"})))
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(subprocess.run, ["node", "scripts/wa_pharmacies_regence.cjs", folder, zipfile], check=True),
                    pool.submit(subprocess.run, ["node", "scripts/wa_pharmacies_finders.cjs", folder], check=True)]
            for job in jobs:
                job.result()
        validate_searches(folder, zips)
        (folder / "checked").write_text(datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat())
    return date.fromisoformat((folder / "checked").read_text())


def build(folder):
    with httpx.Client(timeout=180, follow_redirects=True) as client:
        directory, dates = read_books(folder, client)
        if not (folder / "wp.pdf").exists():
            pharmacies.download(client, WELLPOINT, folder / "wp.pdf")
        with ThreadPoolExecutor(max_workers=2) as pool:
            finders = pool.submit(collect_finders, folder, directory)
            records, count = ambetter(folder, client)
            checked = finders.result()
    primary = json.loads((WA / "data/zip-counties.json").read_text())
    shared = json.loads((WA / "data/shared-zips.json").read_text())
    chpw = [row for entries in directory.values() for row in entries]
    counties = {"|".join([row[0], row[1], row[3]]): c for c, entries in directory.items() for row in entries}
    result = pharmacies.build(chpw, records, kaiser=KAISER)
    rows = [s for s in result.pop("rows") if counties.get(key(s)) != "King"
            and (s["zip"] in shared or primary.get(s["zip"]) != "King" or key(s) in counties)]
    centers = {}
    for county in COUNTIES:
        centers.update(json.loads((WA / slug(county) / "data/zips.json").read_text()))
    pins = add_regence_stores(folder, rows, primary, centers)
    rows.sort(key=lambda s: (s["name"], s["street"]))
    result.update(chpwUpdated=dates, facilityFiles=count)
    finder = compile_matches(folder, rows, checked, statewide=True)
    matches = finder.pop("matches")
    addresses = {str(i): (s["street"], s["city"], s["zip"]) for i, s in enumerate(rows)}
    for evidence in matches.values():
        if isinstance(evidence.get("regence"), dict):
            evidence["regence"].pop("point", None)
    local = split(rows, counties, geocode(folder, addresses), primary, shared, pins)
    files = {}
    for county, stores in local.items():
        data = WA / slug(county) / "data"
        files[data / "pharmacies.json"] = dict(result, rows=stores)
        subset = {key(s): matches[key(s)] for s in stores if key(s) in matches}
        files[data / "pharmacy-finders.json"] = dict(finder, matches=subset)
    return files


def counts(files):
    totals = Counter()
    seen = set()
    for path, payload in files.items():
        if path.name == "pharmacies.json":
            rows = payload["rows"]
            keys = {key(s) for s in rows}
            if len(keys) != len(rows) or not seen.isdisjoint(keys):
                raise ValueError(f"Duplicate county pharmacy key in {path}")
            seen.update(keys)
            finder = files[path.with_name("pharmacy-finders.json")]
            if not finder["matches"].keys() <= keys:
                raise ValueError(f"Finder without a corresponding store in {path}")
            totals["stores"] += len(rows)
            totals["counties"] += bool(rows)
            for flag in ("page", "network", "point", "zipApproximation"):
                totals[flag] += sum(flag in s for s in rows)
            for store in rows:
                if not store.get("page") and "network" not in store and not store.get("kaiser"):
                    if key(store) not in finder["matches"]:
                        raise ValueError("Store lacks listing or finder evidence")
        else:
            for match in payload["matches"].values():
                totals.update(match.keys())
    return totals


def save(files):
    previous = {path: json.loads(path.read_text()) for path in files if path.exists()}
    now = counts(files)
    print(now)
    if now["counties"] < 37 or now["page"] < 600 or now["network"] < 500 or now["point"] < now["stores"] * 0.75:
        raise ValueError("Review low county pharmacy coverage")
    for metric, before in counts(previous).items():
        if metric != "zipApproximation" and now[metric] < 0.9 * before:
            raise ValueError(f"Review decline in {metric}: {before} to {now[metric]}")
    for path, old in previous.items():
        current = files[path]
        if path.name == "pharmacies.json":
            if len(current["rows"]) < 0.75 * len(old["rows"]):
                raise ValueError(f"Review large drop in pharmacy locations in {path}")
            if current["facilityFiles"] < old["facilityFiles"]:
                raise ValueError("Ambetter index shrank")
            pairs = [(current["updated"], old["updated"])]
            pairs += [(current["chpwUpdated"][y], d) for y, d in old["chpwUpdated"].items()]
        else:
            pairs = [(current[k], old[k]) for k in ("checked", "wellpointPublished")]
        if any(date.fromisoformat(a) < date.fromisoformat(b) for a, b in pairs):
            raise ValueError(f"Older pharmacy source: {path}")
    for path, payload in files.items():
        staged = path.with_suffix(".tmp")
        staged.write_text(json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n")
        staged.replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Reuse one snapshot's source files during development only")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        folder = args.cache or Path(temp)
        folder.mkdir(parents=True, exist_ok=True)
        save(build(folder))
