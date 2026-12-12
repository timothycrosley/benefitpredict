"""Enrollment counties and separate, evidence-specific medical network locations."""
import hashlib
import json
import re
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import httpx
import ijson

from .filings import OIC_PAGE, parse_rate_schedule
from .pharmacies import download, facility_urls


def medical_facilities(records, plans):
    """Only count physical clinics and hospitals explicitly tied to the plan and year."""
    for row in records:
        types = set(row.get("facility_type") or [])
        if not types.intersection({"CLINIC", "FQHC", "RHC", "HOSPITAL"}):
            continue
        for plan in row["plans"]:
            for year in plan["years"]:
                key = f"{year}:{plan['plan_id']}"
                if key in plans:
                    for addr in row["addresses"]:
                        if addr.get("city") and addr.get("state") and not re.match(r"P\.?\s*O\.? BOX", addr["address"], re.I):
                            yield key, addr["state"].upper(), addr["city"].strip().title()


def ambetter(client, folder, books, log):
    keys = {f"{y}:{p['id']}" for y, b in books.items() for p in b["plans"] if p["carrier"] == "ambetter"}
    urls = facility_urls(client, folder)

    def read(url):
        path = folder / Path(url).name
        download(client, url, path)
        with path.open("rb") as src:
            result = set(medical_facilities(ijson.items(src, "item"), keys))
        path.unlink()
        return result

    cities = defaultdict(lambda: defaultdict(set))
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i, rows in enumerate(pool.map(read, urls), 1):
            for key, state, city in rows:
                cities[key][state].add(city)
            log(f"Ambetter medical facilities {i}/{len(urls)}")
    if set(cities) != keys or any("Seattle" not in c.get("WA", ()) for c in cities.values()):
        raise ValueError("Missing Ambetter medical listings")
    return {k: {s: sorted(v) for s, v in sorted(c.items())} for k, c in sorted(cities.items())}


COUNTIES = set(("Adams|Asotin|Benton|Chelan|Clallam|Clark|Columbia|Cowlitz|Douglas|Ferry|Franklin|Garfield|"
                "Grant|Grays Harbor|Island|Jefferson|King|Kitsap|Kittitas|Klickitat|Lewis|Lincoln|Mason|"
                "Okanogan|Pacific|Pend Oreille|Pierce|San Juan|Skagit|Skamania|Snohomish|Spokane|Stevens|"
                "Thurston|Wahkiakum|Walla Walla|Whatcom|Whitman|Yakima").split("|"))
CHPW = "https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/member/directory/{}/CHPW_CS_MM131_Combined_Directory.pdf"
REG = {
    "2026": "https://beonbrand.getbynder.com/m/272d1ebeceedbf3c/original/2026-WA-Network-Map-and-Fact-Sheet-IAFN-ICON-Digital.pdf",
    "2027": "https://beonbrand.getbynder.com/asset/6dff67ff-a1a7-4113-90cf-87a5c6b77d0a/Consumer-Plan-Brochure-Regence-Individual-2027-WA.pdf",
}
KAISER = "https://healthy.kaiserpermanente.org/washington/get-care/traveling/care-inside-KP-area"


def enrollment(text, year, wanted):
    """Match the nine rating-area rows by HIOS ID. Never use these for care availability."""
    for block in text.split("HIOS Plan ID:")[1:]:
        pid = block.split()[0]
        if pid not in wanted:
            continue
        if not re.search(rf"Effective Date:\s+0?1/0?1/{year}\b", block):
            raise ValueError(f"{pid}: wrong plan year")
        table = block.split("Plan Geographic Availability")[1].split("Plan Rates")[0]
        rows = re.findall(r"^ *([1-9]) +(Yes|No|N/A) *(.*)$", table, re.M)
        if "".join(r[0] for r in rows) != "123456789":
            raise ValueError(f"{pid}: incomplete rating areas")
        counties = set()
        for _, flag, names in rows:
            if flag == "Yes":
                counties.update(x.strip() for x in re.split(r", *(?:and )?| and ", names))
        if "King" not in counties or counties - COUNTIES:
            raise ValueError(f"{pid}: check counties {counties - COUNTIES}")
        yield pid, sorted(counties)


def hospitals(text):
    """Premera and LifeWise publish a two-column list with explicit 'none' rows."""
    if "NETWORK HOSPITALS BY COUNTY" not in text:
        raise ValueError("Missing hospital list")
    found = {c for c in COUNTIES if re.search(rf"(?m)(?:^ *|  ){c} *\**(?:  |$)", text)}
    empty = set(re.findall(r"(?m)^ *([A-Za-z]+) *\** *[^\n]*\n *none\b", text))
    if found != COUNTIES or empty != {"Douglas", "Skamania", "Wahkiakum"}:
        raise ValueError(f"Review hospital directory layout or changes: {COUNTIES-found}, {empty}")
    return sorted(found - empty)


def primary_care(text):
    pages = text.split("\f")
    headings = [s.strip().split("\n")[0].strip() for s in pages]
    start = headings.index("Primary Care")
    first = headings.index("Primary Care", start + 1)
    end = headings.index("Specialist", first + 1)
    index = "\n".join(pages[start:first]).split("\nSpecialist\n")[0]
    counties = {c.title() for c in re.findall(r"^ *([A-Z ]+) COUNTY +\d+", index, re.M)} & COUNTIES
    states = defaultdict(set)
    for city, state in re.findall(r"(?:^|  )([A-Za-z.'-]+(?: [A-Za-z.'-]+)*), ([A-Z]{2}) \d{5}", "\n".join(pages[first:end]), re.M):
        if state != "WA":
            states[state].add(city)
    if "King" not in counties or len(counties) < 30 or set(states) != {"ID", "OR"}:
        raise ValueError("Review CHPW primary care index")
    return dict(counties=sorted(counties), cities={k: sorted(v) for k, v in sorted(states.items())},
                page=start + 1, updated=re.search(r"current as of ([0-9/]+)", text)[1])


def network_files(year):
    urls = {"regence": REG[year], "chpw": CHPW.format(year),
            "premera": f"https://www.premera.com/documents/063145_{year}.pdf"}
    if year == "2026":
        urls["lifewise"] = "https://www.lifewisewa.com/documents/050819_2026.pdf"
    return urls


def networks(year, get_text):
    groups = {}
    for carrier, url in network_files(year).items():
        text = get_text(url)
        if carrier == "chpw":
            if year not in text.split("\f")[0]:
                raise ValueError("Wrong CHPW directory year")
            item = primary_care(text)
        elif carrier == "regence":
            expected = ["Idaho", "Oregon", "Utah", "BlueCard", "Individual Connect"]
            if year == "2027":
                expected += ["North Dakota", "Preferred Blue PPO"]
            page = next((i for i, body in enumerate(text.split("\f"), 1) if all(x in body for x in expected)), None)
            if not page:
                raise ValueError("Review Regence network map")
            item = dict(page=page, states=["ID", "OR", "UT"] + (["ND"] if year == "2027" else []))
        else:
            if year not in text[:100] or ("Individual Signature" if carrier == "premera" else "LifeWise Primary") not in text[:150]:
                raise ValueError("Unexpected hospital network")
            item = dict(counties=hospitals(text))
        groups[carrier] = dict(source=url, **item)
    # Visiting-member guide is regional and not plan-year-specific. Confirm eligibility.
    groups["kaiser"] = dict(source=KAISER, states=["CA", "CO", "DC", "GA", "HI", "MD", "OR", "VA"])
    return groups


def verify_rates(year, plans, filings):
    """Fail closed when a filing changes. Benefit details need review before a plan can be added."""
    expected = {p["id"]: p for p in plans}
    checked = set()
    for row in filings:
        pid = row["id"]
        if pid in checked or pid not in expected:
            raise ValueError(f"Review new or duplicate King County plan for {year} {pid}")
        for key in ("premiums", "carrier", "metal", "standard"):
            if row[key] != expected[pid][key]:
                raise ValueError(f"Review changed {key} for {year} {pid}")
        checked.add(pid)
    if checked != expected.keys():
        raise ValueError(f"Missing {year} rates for {sorted(expected.keys() - checked)}")


def build(books, index, get_text):
    result = {}
    for year, book in books.items():
        wanted = {p["id"] for p in book["plans"]}
        plans = {}
        filings = []
        links = re.findall(rf'href="(/sites/default/files/[^"]+\.pdf)"[^>]*>\s*{year} plan rates', index)
        for href in links:
            url = "https://www.insurance.wa.gov" + href
            text = get_text(url)
            filings.extend(parse_rate_schedule(text))
            for pid, counties in enrollment(text, year, wanted):
                if pid in plans:
                    raise ValueError(f"Duplicate {year} schedule for {pid}")
                plans[pid] = dict(sold=counties, filing=url)
        verify_rates(year, book["plans"], filings)
        if set(plans) != wanted:
            raise ValueError(f"Missing {year} schedules: {wanted - plans.keys()}")
        result[year] = dict(plans=plans, networks=networks(year, get_text))
    return result


CMS = "https://www.cms.gov/marketplace/resources/data/state-based-public-use-files"


def cms_networks(archive, year, plans):
    """Same-year network names and national-network designation from Washington SBE filings."""
    import csv
    import io
    import zipfile

    with zipfile.ZipFile(archive) as z:
        def rows(kind):
            name, = [f for f in z.namelist() if re.fullmatch(rf"WA{kind}\d+\.csv", f)]
            with z.open(name) as src:
                for row in csv.DictReader(io.TextIOWrapper(src, encoding="cp1252")):
                    if row["STATE CODE"] == "WA" and row["BUSINESS YEAR"] == year:
                        yield row

        names = {(r["ISSUER ID"], r["NETWORK ID"]): r["NETWORK NAME"].strip() for r in rows("Networks")}
        found = {}
        for r in rows("Plans"):
            pid = r["STANDARD COMPONENT ID"]
            if pid not in plans:
                continue
            network = names[r["ISSUER ID"], r["NETWORK ID"]]
            flag = r["NATIONAL NETWORK"]
            item = {"name": network, "national": flag == "Yes", "type": r["PLAN TYPE"]}
            if not network or flag not in {"Yes", "No"} or found.setdefault(pid, item) != item:
                raise ValueError(f"Review conflicting network information for {pid}")
        if found.keys() != plans.keys():
            raise ValueError("CMS network file missing plans")
        for pid, item in found.items():
            plans[pid]["cms"] = item


def collect(client, folder, books, log):
    def get(url):
        path = folder / (hashlib.sha256(url.encode()).hexdigest()[:16] + "-" + url.split("/")[-1])
        if not path.exists():
            log(f"Reading {path.name}")
            download(client, url, path)
        return path

    def read_pdf(url):
        return subprocess.run(["pdftotext", "-layout", str(get(url)), "-"],
                              capture_output=True, text=True, check=True).stdout

    data = build(books, get(OIC_PAGE).read_text(), read_pdf)
    index = get(CMS).read_text()
    guide = get(KAISER).read_text()
    if not re.search(r"routine and specialty care.*California, Colorado, Georgia, Hawaii, Maryland, Oregon, Virginia, Washington, and Washington, D.C.", guide):
        raise ValueError("Review Kaiser visiting-member regions")
    for year, entry in data.items():
        link = f"/files/zip/washingtonsbepuf{year}.zip"
        if link in index:
            cms_networks(get("https://www.cms.gov" + link), year, entry["plans"])
        elif year == "2026":
            raise ValueError("Washington CMS file missing")
    return data


def publish(site, data, locations):
    for key, cities in locations.items():
        year, pid = key.split(":")
        data[year]["plans"][pid]["cities"] = cities
    target = site / "data/areas.json"
    snapshot = {"checked": datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat(), "years": data}
    if target.exists():
        for y, old in json.loads(target.read_text())["years"].items():
            for pid, row in old["plans"].items():
                current = data[y]["plans"][pid]
                before = len(row.get("cities", {}).get("WA", []))
                if len(current.get("cities", {}).get("WA", [])) < before * .9 or ("cms" in row and "cms" not in current):
                    raise ValueError(f"Review loss of geographic data for {y} {pid}")
    with TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / target.name
        staged.write_text(json.dumps(snapshot, separators=(",", ":"), sort_keys=True) + "\n")
        staged.replace(target)


def refresh(site, log=print):
    books = json.loads((site / "data/plans.json").read_text())
    with TemporaryDirectory() as tmp, httpx.Client(timeout=120, follow_redirects=True) as client:
        folder = Path(tmp)
        data = collect(client, folder, books, log)
        locations = ambetter(client, folder, books, log)
        publish(site, data, locations)
