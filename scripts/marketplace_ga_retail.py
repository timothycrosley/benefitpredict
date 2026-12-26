"""Private Georgia CareSource retail pilot. No service area inference or price credit."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import duckdb

from scripts.national_address import street_keys
from scripts.national_registry import REG
from scripts.national_verify import require
from scripts.wa_storage import ROOT

FILE = ROOT / "raw/parity20/pharmacies-e2fa3ebff49c3e4e"
SHA = "c6e3eda789403d28e47659814b5f7ab9a3b6bd4e937fb932a73cabd7cf09c1a7"
URL = "https://www.caresource.com/vendor/ga/data/20261212/providers_GA_pharm.json"
DATE = "2026-12-12"
ROSTER = "11bbc9e796258b3bcf22edc92c9bd49f0819f71fb4c420cf8b753c1d93b1fe25"
TAX = "3336C0003X"
EXCLUDE = re.compile(
    r"SPECIALTY|MAIL|LONG TERM|\bLTC\b|COMPOUND|INFUSION|HOSPITAL|CLINIC|VETERAN|MILITARY|DISPENSING",
    re.IGNORECASE,
)


def pin(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def normalize(text):
    return " ".join(re.findall("[A-Z0-9]+", text.upper()))


def registry(q):
    return q.execute(
        """select npi,kind,city,postal,tax,organization from read_parquet(?)
       where state='GA' and kind='2' and list_contains(string_split(tax,' '),'3336C0003X')
       order by npi""",
        [str(REG / "registry.parquet")],
    ).fetchall()


REG_PIN = "0f05a1fd2985dd9e26ee47ca7e6a6356fa8a8b2988c23fb1a9dc2aa5cc8730e0"


def places(ids, indexed=None):
    """Existing web overlap only. Never turn ZIP-based web assignment into county evidence."""
    rows = []
    for path in sorted(Path("site/us/places").glob("13[0-9][0-9][0-9].json")):
        local = json.loads(path.read_bytes())
        for row in local["sites"]:
            if row[0] != "Pharmacy":
                continue
            shared = (
                sorted(set(local["matches"][row[6]]) & set(ids))
                if type(row[6]) is int
                else []
            )
            rows.append((row[1], row[2], row[3], row[4], shared))
            if indexed is not None:
                indexed.append((path.stem, rows[-1]))
    return rows


def address_key(street, city, postal):
    keys = street_keys(street)
    if (
        not keys
        or not street.strip()[0].isdigit()
        or not normalize(city)
        or not re.fullmatch(r"[0-9]{5}", postal)
    ):
        return None
    return re.sub(" ", "", keys[-1]), normalize(city), postal


def screen(rows, ids, registered, streets, prior):
    require(
        ids and all(re.fullmatch("60224GA00[12][0-9]{4}", pid) for pid in ids),
        "Georgia HIOS scope",
    )
    blocked = Counter()
    retail = {}
    seen = Counter(str(r["npi"]) for r in rows)
    occupied = Counter(
        address_key(a["address"], a["city"], str(a["zip"]))
        for r in rows
        for a in r["addresses"]
    )
    by_npi = defaultdict(list)
    for npi, kind, city, postal, tax, organization in registered:
        by_npi[npi].append((kind, city, postal, tax, organization))
    address_by_npi = defaultdict(set)
    for npi, street, city, postal in streets:
        address_by_npi[npi].add(address_key(street, city, postal))
    existing = defaultdict(set)
    for _, street, city, postal, plans in prior:
        existing[address_key(street, city, postal)].update(plans)
    overlap = 0
    for r in rows:
        npi = str(r["npi"])
        name = r["facility_name"]
        if r["type"] != "FACILITY" or r["facility_type"] != [
            "Community/Retail Pharmacy"
        ]:
            blocked["not community retail"] += 1
            continue
        if EXCLUDE.search(name):
            blocked["nonretail name"] += 1
            continue
        if (
            not re.fullmatch("[12][0-9]{9}", npi)
            or seen[npi] != 1
            or r["last_updated_on"] != DATE
        ):
            blocked["identity or date"] += 1
            continue
        links = [p for p in r["plans"] if p["plan_id"] in ids and 2027 in p["years"]]
        if (
            len(links) != len(ids)
            or {p["plan_id"] for p in links} != set(ids)
            or any(
                p["plan_id_type"] != "HIOS-PLAN-ID"
                or p["network_tier"] != "PREFERRED"
                or p["years"] not in ([2027], [2026, 2027])
                or not all(type(y) is int for y in p["years"])
                for p in links
            )
        ):
            blocked["plan or tier conflict"] += 1
            continue
        if len(r["addresses"]) != 1:
            blocked["address count"] += 1
            continue
        a = r["addresses"][0]
        key = address_key(a["address"], a["city"], str(a["zip"]))
        if (
            a["state"] != "GA"
            or not key
            or (a.get("address_2") or "").strip()
            or occupied[key] != 1
        ):
            blocked["ambiguous address"] += 1
            continue
        if len(by_npi[npi]) != 1:
            blocked["missing retail NPI"] += 1
            continue
        kind, city, postal, tax, org = by_npi[npi][0]
        if (
            kind != "2"
            or TAX not in tax.split()
            or normalize(city) != key[1]
            or postal != key[2]
        ):
            blocked["type or locality"] += 1
            continue
        if not normalize(name) or normalize(name) != normalize(org):
            blocked["legal name mismatch"] += 1
            continue
        if address_by_npi[npi] != {key}:
            blocked["unverified street"] += 1
            continue
        retail[npi] = (name, a["address"], a["city"], key[2])
        overlap += len(existing[key] & set(ids))
    return retail, {
        "held": dict(blocked),
        "sites": len(retail),
        "site_plan_links": len(retail) * len(ids),
        "prior_street_plan_overlap": overlap,
        "coverage_credit": 0,
    }


ADDRESS_PIN = "96f89c0fdaed5ee285e156cf1c7fd307f87d63a579d8649939d60b56f311f5a4"
PRIOR_PIN = "f62e9ca03ce21c6bd1f8bcab2ca5f04b057fe0ddbcd184fe397e77e429307dfd"
NOVEMBER = Path(
    "/home/timothycrosley/Projects/benefitpredict/build/offline/registry.parquet"
)


def addresses(q, registered):
    # Previous NPPES address projection, independent of the issuer directory.
    return q.execute(
        """select npi,address,city,postal from read_parquet(?) where state='GA'
        and npi in (from unnest(?)) order by npi,address,city,postal""",
        [str(NOVEMBER), [r[0] for r in registered]],
    ).fetchall()


def residuals(sites, ids, indexed, offered):
    """Compare to old display locations. Their county labels are not site evidence."""
    membership = defaultdict(set)
    groups = defaultdict(set)
    for county, (_, street, city, postal, plans) in indexed:
        key = address_key(street, city, postal)
        membership[key].update(plans)
        groups[key].add(county)
    counts = Counter()
    outside = set()
    for npi, (_, street, city, postal) in sites.items():
        key = address_key(street, city, postal)
        for plan in ids:
            if plan in membership[key]:
                counts["prior_address_link"] += 1
            elif not groups[key]:
                counts["unresolved_address"] += 1
            elif any((plan, county) in offered for county in groups[key]):
                counts["prior_address_missing_link"] += 1
            else:
                counts["prior_address_outside_display_area"] += 1
                outside.add(npi)
    return {"link_comparison": dict(counts), "outside_display_sites": len(outside)}


def directory_age(as_of):
    """Use the existing one-year directory recency screen, independent of enrollment."""
    updated = date.fromisoformat(DATE)
    age = (as_of - updated).days
    return {
        "as_of": as_of.isoformat(),
        "directory_age_days": age,
        "within_directory_window": 0 <= age <= 365,
        "patient_age_limits": None,
        "accepting_new_patients": None,
    }


def audit(db, *, as_of=date(2026, 12, 25)):
    plans = [
        tuple(r)
        for r in db.execute(
            "select distinct plan from canonical_offering where state='GA' and issuer='60224' order by plan"
        )
    ]
    require(pin(plans) == ROSTER, "CareSource plan drift")
    ids = [p for (p,) in plans]
    with FILE.open("rb") as stream:
        payload = stream.read(7_236_732)
    require(hashlib.sha256(payload).hexdigest() == SHA, "CareSource file drift")
    rows = json.loads(payload)
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "300MB",
            "temp_directory": "",
            "max_temp_directory_size": "0GB",
        }
    ) as q:
        registered = registry(q)
        require(pin(registered) == REG_PIN, "December retail NPPES projection drift")
        streets = addresses(q, registered)
        require(
            pin(streets) == ADDRESS_PIN,
            "November retail NPPES address projection drift",
        )
    indexed = []
    prior = places(ids, indexed)
    require(pin(prior) == PRIOR_PIN, "Georgia pharmacy overlap baseline changed")
    sites, report = screen(rows, ids, registered, streets, prior)
    require(
        (
            report["sites"],
            report["site_plan_links"],
            report["prior_street_plan_overlap"],
        )
        == (42, 798, 608),
        "Georgia screening drift",
    )
    offered = {
        tuple(r)
        for r in db.execute(
            "select plan,county from canonical_offering where state='GA' and issuer='60224'"
        )
    }
    require(len(offered) == 2489, "Georgia plan area drift")
    report.update(residuals(sites, ids, indexed, offered))
    report.update(directory_age(as_of))
    report.update(
        address_projection=ADDRESS_PIN,
        prior_projection=PRIOR_PIN,
        scope="Directory observations only. Exact listed ZIP and city. No county assignment, enrollment, CSR, network availability, prices or cost sharing. Prior street matches do not establish NPI-level overlap. No age or new patient criteria were supplied. Show dated historical results only outside the directory window.",
        plans=ids,
        year=2027,
        tier="PREFERRED",
        source=URL,
        sha=SHA,
        updated=DATE,
        retrieved=None,
        prior_site_plan_links=sum(len(r[-1]) for r in prior),
        registry_projection=REG_PIN,
    )
    return sites, report


def listing_pin(db):
    rows = [
        tuple(r)
        for r in db.execute("""select plan,county from canonical_offering
       where state='GA' and issuer='60224' order by plan,county""")
    ]
    return pin(rows)


def build(db):
    """Regenerate an independent private cache and return its location and hash."""
    import tempfile

    from scripts.wa_storage import data_directory, reservation

    with reservation(1_000_000) as root:
        sites, report = audit(db)
        payload = json.dumps(
            {"listings": listing_pin(db), "sites": sites, "report": report},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        require(len(payload) <= 100_000, "Unexpected Georgia cache size")
        path = (
            Path(
                tempfile.mkdtemp(
                    prefix="ga-retail-",
                    dir=data_directory(root / "reports/national-discovery"),
                )
            )
            / "sites.json"
        )
        with path.open("xb") as f:
            f.write(payload)
        digest = hashlib.sha256(payload).hexdigest()
        require(
            hashlib.sha256(path.read_bytes()).hexdigest() == digest,
            "Georgia cache write failed",
        )
        return path, digest


CACHE = ROOT / "reports/national-discovery/ga-retail-oxepiu9_/sites.json"
CACHE_SHA = "1f11079360c1e87ff5e3244723623f625425c2f0f59e8c799b364dc00aa532f9"


def load(db):
    """Return the reviewed 2026-12-25 snapshot, without reopening raw data."""
    with CACHE.open("rb") as f:
        payload = f.read(100_001)
    require(
        len(payload) <= 100_000 and hashlib.sha256(payload).hexdigest() == CACHE_SHA,
        "Georgia cache drift",
    )
    data = json.loads(payload)
    require(data["listings"] == listing_pin(db), "Georgia plan area drift")
    report = data["report"]
    require(
        pin([(p,) for p in report["plans"]]) == ROSTER
        and report["sha"] == SHA
        and report["registry_projection"] == REG_PIN
        and report["address_projection"] == ADDRESS_PIN
        and report["prior_projection"] == PRIOR_PIN
        and report["source"] == URL
        and report["updated"] == DATE
        and report["year"] == 2027
        and report["tier"] == "PREFERRED"
        and report["coverage_credit"] == 0
        and report["sites"] == len(data["sites"]),
        "Georgia source drift",
    )
    return {npi: tuple(site) for npi, site in data["sites"].items()}, report
