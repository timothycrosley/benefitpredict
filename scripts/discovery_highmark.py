"""Offline PA Highmark audit. No price ingestion or candidate writes.

Run python -B -m scripts.discovery_highmark from the discovery checkout.
"""

import csv
import gzip
import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import ijson

from scripts.discovery_continuity import historical, previous, unique
from scripts.discovery_ky import plans, rows
from scripts.discovery_rates import AGES, SHA, URL, digest, require

LOCAL = Path("build/discovery-highmark")
RBIS = Path("build/discovery-ky/rbis")
CACHE = Path.home() / "Projects/benefitpredict/build/highrates"
SSD = Path("/mnt/benefitpredict")
PUF = SSD / "raw/parity20/pennsylvaniasbepuf2026.zip"
DATA = Path("site/us/data")
GUIDE = "https://providers.highmark.com/resources-and-education/highmark-provider-manual/chapter-2-product-information/unit-1-product-overview.html"
FILES = {
    "33709": (
        "pa.pdf",
        "https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/highmark-rate-change-decision-indv-mkt.pdf",
        "465ba06b08d065c6ffe1cc224d27968d09cab83f1bc7713879ee961e0d2007e2",
        84,
        135,
        138,
        144,
    ),
    "79962": (
        "hbg.pdf",
        "https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/hbg-rate-change-decision-indv-mkt.pdf",
        "17f9e7607f0bf9cb57c7167402ab568bd52b0db8c0ae95b4c88edc4caa80dae8",
        63,
        79,
        80,
        87,
    ),
}
INDEXES = {
    "363": (
        "pa",
        "Blue_Cross_Blue_Shield_of_Pennsylvania",
        "e157d0a495cc124c43ad8c08459707a7bb34032d6cbb34015fb0a32cae83588c",
    ),
    "378": (
        "pa",
        "Blue_Shield_of_Pennsylvania",
        "2c11af767c7cca1c58dcfe10fe8f7b0b8dfbc47b52b25062dde15c99efab772d",
    ),
    "301": (
        "wny",
        "Blue_Shield_of_Western_New_York",
        "716ad4631438e87df5b3922044e7dc7ff36ab378570c0569abe74dd0dc78005c",
    ),
    "800": (
        "nny",
        "Blue_Shield_of_Northeastern_New_York",
        "f6fea2e4b9d48213a089058a0e46d70a19c3a827a12f361fe38cdfa43a2a7985",
    ),
}
# 2027 filed network designation, preliminary CMS network, service area, local schedule.
ZONES = {
    "AC": ("33709", "PAN004", "PAS001", "328"),
    "AD": ("33709", "PAN004", "PAS002", "328"),
    "F": ("33709", "PAN003", "PAS003", "8010"),
    "I": ("33709", "PAN002", "PAS004", "8016"),
    "O": ("33709", "PAN005", "PAS007", "8016"),
    "L": ("33709", "PAN006", "PAS005", None),
    "Z": ("79962", "PAN003", "PAS009", "8010"),
    "U": ("79962", "PAN007", "PAS008", "637"),
}
HEADERS = {
    "328": "Keystone Health Plan West",
    "8010": "PremierBlue Shield",
    "8016": "ACA Select",
    "637": "FPLIC PPO",
}
PERIOD = ("2027-01-01", "2027-12-31")
PLAN = re.compile(
    r"(\d{5}PA\d{7})\s+(.+?)\s{2,}(PPO|EPO)\s+.+?\s+On/Off\s+([A-Z]{1,2})\s+([\d,]+)"
)
RATE = re.compile(
    r"(\d{5}PA\d{7})\s+Rating Area (\d)\s+Tobacco User/Non-Tobacco User\s+(0-14|64 and over|\d+)\s+([\d,]+\.\d\d)\s+([\d,]+\.\d\d)"
)


def cell_cents(value, county):
    if not re.fullmatch(r"\$[\d,]+\.\d\d", value) and not (
        county == "42099" and re.fullmatch(r"\d{3}\.\d{1,2}", value)
    ):
        return None
    return int(Decimal(value.removeprefix("$").replace(",", "")) * 100)


def filed_rates(pdf, issuer, first, start, end):
    pages = subprocess.check_output(
        ["pdftotext", "-layout", pdf, "-"], text=True
    ).split("\f")
    terms = pages[FILES[issuer][3] - 1]
    expect = (
        ("KHPW", "PremierBlue Shield Preferred", "ACA Select", "Together Blue")
        if issuer == "33709"
        else ("FPLIC Custom PPO", "PremierBlue Shield Preferred")
    )
    require(
        all(x in terms for x in expect) and "Table 14. Network Factors" in terms,
        "Network factors missing",
    )
    declared = {}
    for i in range(first, start):
        for line in pages[i - 1].splitlines():
            if m := PLAN.search(line):
                pid, name, kind, zone, area = m.groups()
                require(
                    pid not in declared and ZONES[zone][0] == issuer == pid[:5],
                    "Unexpected design",
                )
                declared[pid] = {
                    "name": name,
                    "plan_type": kind,
                    "zone": zone,
                    "areas": area.split(","),
                    "plan_page": i,
                }
    bands = defaultdict(list)
    full = "\n".join(pages)
    require(
        all(
            v in full
            for v in (
                "01/01/2027",
                "12/31/2027",
                "Individual Rate*",
                "Individual Tobacco Rate*",
            )
        ),
        "Review rate columns",
    )
    for page, body in enumerate(pages, 1):
        for match in RATE.finditer(body):
            pid, area, age, base, tobacco = match.groups()
            if pid not in declared:
                continue
            a, b = [int(s.replace(",", "").replace(".", "")) for s in (base, tobacco)]
            require(0 < a <= b, "Unexpected premium")
            bands[pid, area].append((age, a, b, page))
    require(
        bands.keys()
        == {(pid, area) for pid, p in declared.items() for area in p["areas"]},
        "Unmatched schedules",
    )
    for (pid, area), values in bands.items():
        require([t[0] for t in values] == AGES, "Incomplete rate schedule")
        declared[pid].setdefault("rates", {})[area] = {
            "monthly_cents": [t[1] for t in values],
            "tobacco_monthly_cents": [t[2] for t in values],
            "pages": sorted({t[3] for t in values}),
        }
    return declared


def center(w, axis):
    return (float(w.attrib[axis + "Min"]) + float(w.attrib[axis + "Max"])) / 2


def county_matrix(pdf, start, end, declared, county):
    # Independently match every filed age-21 gross premium, including plain numeric Perry cells.
    found = {}
    xml = subprocess.check_output(
        ["pdftotext", "-bbox", "-f", str(start), "-l", str(end), pdf, "-"]
    )
    headers = set()
    for i, pg in enumerate(ET.fromstring(xml).findall(".//{*}page"), start):
        items = [
            (center(w, "x"), center(w, "y"), w.text) for w in pg.findall("{*}word")
        ]
        ids = [(y, w) for _, y, w in items if re.fullmatch(r"\d{5}PA\d{7}", w)]
        require({p for _, p in ids} >= declared.keys(), "Incomplete matrix")
        cutoff = min(ids)[0] - 0.2
        cols = sorted(
            (x, county[w.lower()])
            for x, y, w in items
            if y < cutoff and w.lower() in county
        )
        require(
            cols and not headers.intersection(c for x, (c, _) in cols),
            "Duplicate column",
        )
        headers.update(c for x, (c, _) in cols)
        for x, y, w in items:
            if y < cutoff or x < cols[0][0] - 1:
                continue
            _, (c, area) = min(cols, key=lambda t: abs(x - t[0]))
            cents = cell_cents(w, c)
            if cents is None:
                continue
            yy, pid = min(ids, key=lambda t: abs(y - t[0]))
            if pid not in declared:
                continue
            require(
                abs(y - yy) < 0.2
                and (pid, c) not in found
                and declared[pid]["rates"][area]["monthly_cents"][7] == cents,
                "Age-21 county check",
            )
            found[pid, c] = {
                "county_page": i,
                "age21_cents": cents,
                "rating_area": area,
            }
    require(len(headers) == 67, "Missing PA county")
    return found


def scan_header(src):
    names = Counter()
    identifiers = {}
    current = None
    for path, event, value in ijson.parse(src):
        if path in ("reporting_entity_name", "last_updated_on"):
            identifiers[path] = value
        elif path == "provider_references.item":
            if event == "start_map":
                current = []
            if event == "end_map":
                require(
                    current is not None and len(current) == 1,
                    "Missing or mixed provider networks",
                )
                names[current[0]] += 1
                current = None
        elif path == "provider_references.item.network_name.item":
            current.append(value)
        elif path.endswith(".negotiated_prices.item.negotiated_type"):
            return identifiers, names, value
    raise ValueError("No price metadata")


def normalized_hash(file):
    # Cross-index local mirrors differ solely by gzip MTIME. Retain both raw SHA values.
    with file.open("rb") as f:
        header = f.read(10)
        require(header[:4] == b"\x1f\x8b\x08\x08", "Gzip header changed")
        h = hashlib.sha256(header[:4] + b"\0" * 4 + header[8:])
        while chunk := f.read(65536):
            h.update(chunk)
        return h.hexdigest()


def local_urls(base, code):
    n = 1 if code == "637" else 3
    return [
        base + f"2026-11-24_{code.zfill(9)}_in-network-rates_{i:02}_of_{n:02}.json.gz"
        for i in range(1, n + 1)
    ]


def indexed(groups, prefix, base):
    found = defaultdict(set)
    for group in groups:
        for p in group["reporting_plans"]:
            if (
                p["plan_id"][:5] not in FILES
                or p["plan_id_type"] != "hios"
                or p["plan_market_type"] != "individual"
            ):
                continue
            require(
                p["issuer_name"] == "Highmark, Inc." and len(p["plan_id"]) == 10,
                "Index scope",
            )
            title = (
                "HDHP PPO BLUE-DIRECT PAY"
                if p["plan_id"]
                in {
                    "33709PA089",
                    "79962PA029",
                    "33709PA095",
                    "33709PA118",
                    "33709PA098",
                    "33709PA137",
                    "79962PA037",
                    "33709PA150",
                }
                else "DIRECT PAY"
            )
            for code in HEADERS:
                if p["plan_name"] != f"{title}:Highmark, Inc.:{prefix}{code.zfill(9)}":
                    continue
                links = [
                    f["location"]
                    for f in group.get("in_network_files", [])
                    if f["description"] == "Local In-Network Negotiated Rates File"
                ]
                require(
                    sorted(links) == local_urls(base, code),
                    "Missing or mixed local parts",
                )
                found[p["plan_id"]].add(code)
    return found


def inspect_indexes():
    sources = CACHE.parent / "pricecheck19/sources.csv"
    require(
        digest(sources)
        == "f9a92b6fd86bb892f6977c0d9a5d3a7d794589b26d5a00faeaef5d6ccbc4e0ce",
        "Retained manifest changed",
    )
    with sources.open() as f:
        hashes = defaultdict(set)
        for item in csv.DictReader(f):
            if item["source_without_query"].startswith("https://mrfdata.hmhs.com/"):
                hashes[item["source_without_query"]].add(item["sha256"])
    indexes = {}
    parts = defaultdict(list)
    assignments = None
    for prefix, (region, title, sha) in INDEXES.items():
        base = f"https://mrfdata.hmhs.com/files/{prefix}/{region}/inbound/local/"
        path = CACHE / ("2026-12-01_Highmark_" + title + "_index.json")
        require(digest(path) == sha, "Changed HMHS index")
        d = json.loads(path.read_bytes())
        groups = d["reporting_structure"]
        indexes[prefix] = {
            "url": base + path.name,
            "sha256": sha,
            "updated": d["last_updated_on"],
            "entity": d["reporting_entity_name"],
        }
        if region != "pa":
            ny = [
                p
                for g in groups
                for p in g["reporting_plans"]
                if p["plan_id"].startswith("40064NY")
            ]
            require(
                ny and all(p["plan_market_type"] == "group" for p in ny),
                "Review NY individual product",
            )
            indexes[prefix]["group_only"] = sorted({p["plan_id"] for p in ny})
            continue
        links = indexed(groups, prefix, base)
        require(assignments is None or links == assignments, "Index disagreement")
        assignments = links
        for code, label in HEADERS.items():
            for seq, url in enumerate(local_urls(base, code), 1):
                (h,) = hashes[url]
                file = SSD / "archive/blobs" / h[:2] / (h + ".gz")
                require(digest(file) == h, "Retained part digest")
                item = {
                    "url": url,
                    "sha256": h,
                    "sha256_zero_mtime": normalized_hash(file),
                    "part": seq,
                }
                if prefix == "363":
                    with gzip.open(file) as f:
                        info, names, sample = scan_header(f)
                    require(
                        info
                        == {
                            "reporting_entity_name": "Highmark, Inc.",
                            "last_updated_on": "2026-11-16",
                        }
                        and set(names) == {label}
                        and sample == "derived",
                        "File scope or snapshot",
                    )
                    parts[code].append(
                        {
                            "part": seq,
                            "header": label,
                            "references": names[label],
                            "first_basis": sample,
                            "updated": info["last_updated_on"],
                            prefix: item,
                        }
                    )
                else:
                    part = parts[code][seq - 1]
                    require(
                        part["363"]["sha256_zero_mtime"] == item["sha256_zero_mtime"],
                        "Nonduplicate schedule",
                    )
                    part[prefix] = item
    return indexes, parts, assignments


def baseline(state, issuers):
    return unique(
        (
            {"plan": r, "county": f.stem}
            for f in sorted((DATA / (state + "27")).glob("*.json"))
            for r in json.loads(f.read_bytes())["plans"]
            if r["id"][:5] in issuers
        ),
        lambda r: (r["plan"]["id"], r["county"]),
    )


def crosswalk():
    m = json.loads((RBIS / "manifest.json").read_bytes())
    require(m["sha256"] == SHA and m["source"] == URL, "Plan Finder source")

    def read(file):
        require(digest(RBIS / file) == m["files"][file], "Crosswalk changed")
        with (RBIS / file).open() as f:
            yield from (r for r in csv.DictReader(f) if r["issuer"] in FILES)

    plans_now = unique(read("plans.csv"), lambda r: r["hios_id"])
    areas = unique(read("offerings.csv"), lambda r: (r["hios_id"], r["county"]))
    with (
        ZipFile(SSD / "raw/national-discovery/2026-10-20-synthesis.zip") as root,
        root.open("2026-10-20-RBIS.zip") as f,
        ZipFile(f) as z,
    ):
        checks = {}
        ny, _ = plans(rows(z, "INSURANCE_PLAN", checks), {"NY"})
        used = defaultdict(set)
        for a in rows(z, "ISSUER_SERVICE_AREA", checks):
            if a["HIOS Issuer ID"] in FILES and a["Market"] == "Individual":
                used[a["HIOS Issuer ID"], a["Service Area ID"]].add(
                    a["Service Area Name"]
                )
        require(
            all(m["members"][k] == v for k, v in checks.items()),
            "Metadata member changed",
        )
    subset = {k: v for k, v in ny.items() if v["issuer"] == "40064"}
    existing = {k for k, _ in baseline("NY", {"40064"})}
    missing = set(subset) - existing
    require(
        existing < subset.keys()
        and len(missing) == 8
        and all("Child Only" in subset[k]["name"] for k in missing)
        and {p["service_area"] for p in subset.values()} == {"NYS001"},
        "Recheck NY",
    )
    return (
        plans_now,
        areas,
        used,
        {
            "missing_child_only": sorted(missing),
            "ids": len(subset),
            "hold": "All Plan Finder rows use NYS001. State regions differ. NY TiC HIOS groups only.",
        },
    )


def validate_zone(p, r, zone):
    issuer, network, service, code = ZONES[zone]
    require(
        all(
            p[k] == r[k]
            for k in ("state", "year", "issuer", "network", "service_area", "hios_id")
        )
        and (r["issuer"], r["network"], r["service_area"]) == (issuer, network, service)
        and p["exchange"] in ("Both", "On the Exchange")
        and p["published"] == "Yes"
        and (p["effective"], p["expiration"]) == PERIOD
        and p["product"] == p["hios_id"][:10]
        and bool(r["zips"]) == (r["partial"] == "1"),
        "Identity, dates or area conflict",
    )
    return code


def run():
    require(
        digest(PUF)
        == "427a126ed79003bf28eac6630c51aab187d78fec8b3b6d9e87ce3b001491e3ac",
        "Historical PUF",
    )
    history = historical(PUF, "PA", set(FILES))
    guide = LOCAL / "networks.html"
    require(
        digest(guide)
        == "723ca08953731dca9830132e85f64e659b096bcadc98e343fcd9d41a5b2bb8c3",
        "Provider guide changed",
    )
    products, areas, labels, ny = crosswalk()
    existing = baseline("PA", set(FILES))
    counties = {
        v[0].removesuffix(" County").lower(): (c, v[1])
        for c, v in json.loads((DATA / "PA.json").read_bytes()).items()
    }
    files = {}
    plans_filed = {}
    matrix = {}
    for issuer, (name, url, sha, table, first, start, end) in FILES.items():
        pdf = LOCAL / name
        require(digest(pdf) == sha, "Filing changed")
        declared = filed_rates(pdf, issuer, first, start, end)
        matrix.update(county_matrix(pdf, start, end, declared, counties))
        plans_filed.update(declared)
        files[issuer] = {"source": url, "sha256": sha, "network_page": table}
    require(
        plans_filed.keys() == products.keys() and matrix.keys() == areas.keys(),
        "Plan Finder and filings disagree",
    )
    require(existing.keys() <= matrix.keys(), "Baseline county absent from filing")
    indexes, parts, assignments = inspect_indexes()
    direct = set()
    for f in Path("site/us/prices/networks").glob("42*.json"):
        for row in json.loads(f.read_bytes()):
            if row.get("schedule") == "PADS" and row["prices"] and row["derived"]:
                direct.update((product, f.stem) for product in row["products"])
    offers = []
    for (pid, c), cell in sorted(matrix.items()):
        p = products[pid]
        r = areas[pid, c]
        filed = plans_filed[pid]
        zone = filed["zone"]
        code = validate_zone(p, r, zone)
        (label,) = labels[p["issuer"], p["service_area"]]
        require(
            " Zone " + zone + " " in label + " "
            and cell["rating_area"] == r["rating_area"]
            and filed["plan_type"] == p["plan_type"],
            "Zone conflict",
        )
        if p["name"] != filed["name"]:
            require(
                pid == "33709PA0870014" and p["name"] == filed["name"] + " HSA",
                "Plan name drift",
            )
        filed.update(cms=p, area_name=label)
        is_new = (pid, c) not in existing
        if not is_new:
            area = r["rating_area"]
            require(
                existing[pid, c]["plan"]["rates"][area]
                == filed["rates"][area]["monthly_cents"],
                "Base premiums changed",
            )
        linked = assignments.get(p["product"], set())
        if zone == "L":
            require(not linked, "New Together Blue file")
            status = "held_no_index_product"
        elif zone == "U":
            require(linked == {"637", "8016"}, "Review tiered schedule")
            status = "held_tiers"
        else:
            prior_name, relation = previous(r, p, history)
            expected = {
                "328": "Keystone Health Plan West",
                "8010": "Premier BlueShield CPA",
                "8016": "ACA Select Network",
            }
            require(
                prior_name.startswith(expected[code])
                and relation in {"area ID change", "new plan", "added county"},
                "Prior network conflict",
            )
            require(
                linked == ({"328", "8010"} if code != "8016" else {"637", "8016"}),
                "Unexpected schedule set",
            )
            filed.update(prior_network=prior_name, local_schedule=code)
            cell["prior_relation"] = relation
            status = (
                "ppo_professional_lead"
                if code != "8016"
                else ("prior_derived" if (pid[:10], c) in direct else "select_lead")
            )
        filed["index_schedules"] = sorted(linked)
        offers.append({**r, **cell, "missing_in_baseline": is_new, "status": status})
    require(
        len(offers) == 1458
        and sum(o["missing_in_baseline"] for o in offers) == 30
        and {o["county"] for o in offers if o["missing_in_baseline"]} == {"42099"},
        "Reconcile baseline",
    )
    return {
        "state": "PA",
        "plan_year": 2027,
        "reviewed_on": "2026-12-25",
        "integrated": 0,
        "summary": Counter(o["status"] for o in offers),
        "filings": files,
        "plans": plans_filed,
        "age_bands": AGES,
        "links": offers,
        "indexes": indexes,
        "parts": parts,
        "ny_hold": ny,
        "provider_guide": {"url": GUIDE, "sha256": digest(guide)},
        "plan_finder": {"url": URL, "sha256": SHA},
        "historical": {
            "url": "https://www.cms.gov/files/zip/pennsylvaniasbepuf2026.zip",
            "sha256": digest(PUF),
        },
        "limitations": [
            "Plan year 2027 approvals, separate 2026 TiC derived leads. No prices integrated or provider access verified.",
            "Individual product in index, no exact plan ID. Professional schedules only. Exclude distinct facility schedules and tiered products.",
            "Preserve partial ZIP lists, catastrophic restrictions and differences in legal entities. Review HBG under Highmark Inc. index.",
            "Do not combine mirrored rate files. Scope provider and rate group IDs to each part.",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(run(), separators=(",", ":"), sort_keys=True))
