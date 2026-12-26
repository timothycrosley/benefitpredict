"""Private Indiana fee schedule ZIP-area proxies, scoped by county, plan and code."""

import hashlib
import json
from collections import Counter, defaultdict
from math import asin, cos, radians, sin, sqrt

import duckdb

from scripts.marketplace_in_competing import CONFIG, PART, PINS, REPORT, SHA
from scripts.national_distance import US
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

CENTERS = {
    "18003": "25982c37f58bb38c5bc80107c20e345023fb7fbfb9da45a2f771738632622a5f",
    "18057": "00bc9490fabf53dba28e8a192234d81c22b720ffba2b965b27b80158e5abf661",
    "18089": "131c1000bb6b7790f4419b03e3035e15e9390784f8c81ca203b006830b0b0996",
    "18097": "9e99f234cc443f3ab0df9ec5e0631f24477b7bdfba3d0c539b9e2a3835e51fdd",
    "18159": "135a7ea42985f013c091dcdb2715a628e5a7bee7c8b086dfc8eab011039c9f95",
}
PROJECTION = "c931262eef3f213b2267c4a02566e56320e3b3df0558c24c319947c5eda72a1e"
AUDIT = ROOT / "reports/national-discovery/competing-IN-63k0c9x3/audit.json"
AUDIT_SHA = "2458cdbf1b03482b967043580a045af39ea85bf821c252d6514313711ceb2b8b"
SNAPSHOT = "2026-12-01"
DIRECTORY = "2026-12-17"


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def miles(a, b):
    lat, lon = map(radians, a)
    x, y = map(radians, b)
    h = sin((x - lat) / 2) ** 2 + cos(x) * cos(lat) * sin((y - lon) / 2) ** 2
    return round(2 * 3958.8 * asin(sqrt(h)), 1)


def assemble(units, centers):
    # County is part of both keys. An origin can overlap multiple counties.
    coverage = defaultdict(lambda: defaultdict(set))
    destinations = defaultdict(set)
    for county, plan, code, z in units:
        require(z in centers.get(county, {}), "Destination outside county index")
        coverage[county][plan].add(code)
        destinations[county].add(z)
    counties = {}
    uses = Counter()
    links = same = 0
    for county, plans in sorted(coverage.items()):
        require(
            len(destinations[county]) == 1, "Requires distinct service destinations"
        )
        dest = next(iter(destinations[county]))
        points = centers[county]
        for z, point in points.items():
            require(
                len(z) == 5
                and z.isdigit()
                and len(point) == 2
                and 37 < point[0] < 43
                and -89 < point[1] < -84,
                "Malformed Indiana origin",
            )
        origins = {
            z: None if z == dest else miles(point, points[dest])
            for z, point in sorted(points.items())
        }
        require(
            all(value is None or value > 0 for value in origins.values()),
            "Indistinguishable ZIP references",
        )
        uses.update(origins.keys())
        same += sum(map(len, plans.values()))
        links += len(origins) * sum(map(len, plans.values()))
        counties[county] = {
            "destination": dest,
            "origins": origins,
            "plans": {k: sorted(v) for k, v in sorted(plans.items())},
        }
    return counties, {
        "counties": len(counties),
        "units": same,
        "plan_counties": sum(map(len, coverage.values())),
        "county_origins": sum(uses.values()),
        "unique_origins": len(uses),
        "shared_origins": sum(n > 1 for n in uses.values()),
        "origin_units": links,
        "same_area_units": same,
    }


def inputs(db):
    receipt = REPORT / "evidence.json"
    require(
        hashfile(receipt) == PINS[receipt]
        and hashfile(PART) == PINS[PART]
        and hashfile(AUDIT) == AUDIT_SHA,
        "Indiana evidence drift",
    )
    audit = json.loads(AUDIT.read_bytes())
    require(
        audit["source_sha"] == SHA
        and audit["rejected_links"] == 0
        and audit["lost_units"] == 0,
        "Indiana fee scope changed",
    )
    meta = json.loads(receipt.read_bytes())
    for key, name in (("supported", "s"), ("practices", "practices")):
        path = REPORT / (key + ".parquet")
        require(hashfile(path) == meta["files"][path.name], "Participation proof drift")
        db.read_parquet(str(path)).create_view(name)
    # State and county predicates prune the registry to its Indiana row groups.
    registry = db.execute(
        """select npi,kind,county,city,postal,organization from read_parquet(?) where state='IN' and county in ('18003','18057','18089','18097','18159') and npi in (select npi from s union select billing_npi from s) order by all""",
        [str(REG / "registry.parquet")],
    ).fetchall()
    require(
        len(registry) == 26 and digest(registry) == PROJECTION,
        "Registry projection drift",
    )
    by_id = {
        n: (kind, county, city.strip().upper(), z)
        for n, kind, county, city, z, _ in registry
    }
    require(len(by_id) == 26, "Ambiguous registry")
    q = db.execute(
        """select county,plan_id,code,npi,billing_npi,p.city,network,provider,role,cents
        from s join practices p using(county,provider_id,org)
        where tier='PARTICIPATING' and basis='fee schedule' and modifier=''
          and snapshot=?::date and last_updated_on=?::date and source_sha=?""",
        [SNAPSHOT, DIRECTORY, SHA],
    )
    evidence = set()
    units = set()
    records = q.fetchall()
    for county, pid, code, npi, biller, city, network, practice, role, cents in records:
        kind, fips, town, z = by_id[npi]
        require(
            (kind, fips, town) == ("1", county, city.strip().upper())
            and by_id[biller][:2] == ("2", county)
            and by_id[biller][3] == z
            and pid in meta["plans"],
            "Uncorroborated practice ZIP",
        )
        units.add((county, pid, code, z))
        evidence.add((county, pid, code, network, practice, city, role, cents))
    direct = db.execute(
        """select county,plan_id,code,network,provider,city,role,cents
        from read_parquet(?) where state='IN' and year=2027 and starts_with(plan_id,'17575IN')
          and disclosure_level='plan' and basis='fee schedule' and source_sha=? and snapshot=?::date
          and directory_date=?::date and billing_class='professional' and setting='outpatient' and modifier=''""",
        [str(PART), SHA, SNAPSHOT, DIRECTORY],
    ).fetchall()
    require(
        len(records) == 3523
        and len(direct) == len(evidence) == 2626
        and set(direct) == evidence,
        "Unmatched direct links",
    )
    return units


def build():
    centers = {}
    for county, pin in CENTERS.items():
        path = US / "places/centers" / (county + ".json")
        require(hashfile(path) == pin, "ZIP reference changed")
        centers[county] = json.loads(path.read_bytes())
    with duckdb.connect(config=CONFIG) as db:
        units = inputs(db)
    counties, counts = assemble(units, centers)
    require(
        counts
        == {
            "counties": 5,
            "units": 1742,
            "plan_counties": 65,
            "county_origins": 136,
            "unique_origins": 127,
            "shared_origins": 9,
            "origin_units": 51402,
            "same_area_units": 1742,
        },
        "ZIP scope changed",
    )
    return {
        "schema": "in-zcta-v1",
        "snapshot": SNAPSHOT,
        "directory_date": DIRECTORY,
        "source_sha": SHA,
        "method": "Approximate straight-line miles between Census ZIP area reference points, rounded to 0.1 mile. Same area has no mileage estimate.",
        "scope": "Historical professional fee schedule only. The clinician directory and billing registry share a ZIP. Service address, travel distance and appointment availability remain unverified. Select a county for overlapping ZIP areas.",
        "evidence_sha256": digest(
            {
                "centers": CENTERS,
                "registry_projection": PROJECTION,
                "panel": PINS[REPORT / "evidence.json"],
                "participation": PINS[PART],
                "audit": AUDIT_SHA,
                "units": sorted(units),
            }
        ),
        "counts": counts,
        "counties": counties,
    }
