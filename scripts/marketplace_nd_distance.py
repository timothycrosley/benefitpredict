"""Private Preferred Blue ZIP-area references by county, plan and service."""

import json
from collections import Counter, defaultdict

import duckdb

from scripts.marketplace_in_distance import digest, miles
from scripts.marketplace_nd_office import MANIFEST, NETWORK
from scripts.national_distance import US
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

FOLDER = ROOT / "staging/national-coverage/nd-professional-ffa4cctm"
CENTERS_SHA = "727ff892ed68f4baab9d8591268b031ea13a29a76e4ea2d65414ab60106ab7ba"
UNITS_SHA = "c666f0e1bf1e71695012ccc1cc6b86d4c96988f855d9d9fdc384a719baa0b446"
SNAPSHOT = "2026-11-17"
DIRECTORY = "2026-09-11"


def read_units(source, parts):
    with duckdb.connect(
        config={"threads": 1, "temp_directory": "", "memory_limit": "80MB"}
    ) as db:
        rows = db.execute(
            """select county,plan_id,code,postal,npi,biller,role,cents,part,digest
             from read_parquet(?) where state_code='ND' and plan_year=2027 and network=?
             and regexp_full_match(plan_id,'37160ND241[0-9]{4}')
             and regexp_full_match(county,'38[0-9]{3}')
             and updated=? and checked=? and confidence='inferred product match'
             and tier='IN-NETWORK' and billing_class='professional' and basis='negotiated'
             and modifier='' and setting='outpatient' and arrangement='ffs'
             and list_contains(string_split(pos,','),'11') and expiry='9999-12-31'
             and cents>=20 and npi is not null and biller is not null""",
            [str(source), NETWORK, SNAPSHOT, DIRECTORY],
        ).fetchall()
    require(len(rows) == 3376, "Unexpected ND evidence scope")
    return destinations(rows, parts)


def destinations(rows, parts):
    units = defaultdict(set)
    places = {}
    fees = {}
    for county, plan, code, z, npi, biller, role, cents, part, sha in rows:
        require(
            1 <= part <= len(parts) and parts[part - 1]["sha256"] == sha,
            "Disclosure part changed",
        )
        for key in (("npi", npi), ("biller", biller)):
            require(
                places.setdefault(key, (county, z)) == (county, z),
                "Ambiguous ZIP identity",
            )
            require(
                fees.setdefault((key, county, plan, role, code), cents) == cents,
                "Conflicting fee",
            )
        units[county, plan, code].add(z)
    return units


def assemble(units, centers):
    plans = defaultdict(lambda: defaultdict(dict))
    local = defaultdict(set)
    counts = Counter()
    for (county, plan, code), zips in sorted(units.items()):
        require(
            zips and zips <= centers.get(county, {}).keys(),
            "Missing county ZIP reference",
        )
        plans[county][plan][code] = sorted(zips)
        local[county].update(zips)
        counts["unit_destinations"] += len(zips)
        counts["multiple_destinations"] += int(len(zips) > 1)
        counts["origin_units"] += len(centers[county])
        counts["origin_unit_destinations"] += len(zips) * len(centers[county])
    # Each county shares a small reference table. Offer only the destination
    # list at plans[plan][code], never the entire county table.
    counties = {}
    uses = Counter()
    for county, catalog in plans.items():
        points = centers[county]
        for z, point in points.items():
            require(
                len(z) == 5
                and z.isdigit()
                and len(point) == 2
                and 45 < point[0] < 50
                and -105 < point[1] < -96,
                "Malformed North Dakota ZIP reference",
            )
        origins = {
            z: {
                target: None if target == z else miles(point, points[target])
                for target in sorted(local[county])
            }
            for z, point in sorted(points.items())
        }
        require(
            all(v is None or v > 0 for row in origins.values() for v in row.values()),
            "Indistinguishable ZIP references",
        )
        uses.update(points.keys())
        counties[county] = {"plans": dict(catalog), "origins": origins}
    counts.update(
        counties=len(counties),
        units=len(units),
        plan_counties=sum(map(len, plans.values())),
        county_origins=sum(uses.values()),
        unique_origins=len(uses),
        shared_origins=sum(n > 1 for n in uses.values()),
        destinations=len(set().union(*local.values())),
        same_area_units=counts["unit_destinations"],
    )
    return counties, dict(counts)


def build():
    manifest = FOLDER / "manifest.json"
    source = FOLDER / "prices.parquet"
    require(hashfile(manifest) == MANIFEST, "ND manifest drift")
    meta = json.loads(manifest.read_bytes())
    require(
        meta["private"] and hashfile(source) == meta["prices"],
        "ND price evidence drift",
    )
    units = read_units(source, meta["parts"])
    require(
        digest({f"{c}|{k}|{p}": sorted(v) for (c, p, k), v in units.items()})
        == UNITS_SHA,
        "Plan, county, service or ZIP drift",
    )
    files = {c: US / "places/centers" / (c + ".json") for c in {k[0] for k in units}}
    require(
        digest({c: hashfile(path) for c, path in files.items()}) == CENTERS_SHA,
        "ND ZIP reference drift",
    )
    counties, counts = assemble(
        units, {c: json.loads(path.read_bytes()) for c, path in files.items()}
    )
    require(
        counts
        == {
            "counties": 19,
            "units": 564,
            "plan_counties": 174,
            "county_origins": 304,
            "unique_origins": 246,
            "shared_origins": 54,
            "destinations": 29,
            "multiple_destinations": 156,
            "unit_destinations": 830,
            "origin_units": 10200,
            "origin_unit_destinations": 16080,
            "same_area_units": 830,
        },
        "ND coverage changed",
    )
    return {
        "schema": "nd-zcta-v1",
        "snapshot": SNAPSHOT,
        "directory_date": DIRECTORY,
        "network": NETWORK,
        "source_sha": meta["prices"],
        "manifest_sha256": MANIFEST,
        "method": "Approximate straight-line miles between Census ZIP area reference points, rounded to 0.1 mile. Same area has no mileage estimate.",
        "scope": "Preferred Blue PPO historical professional rates inferred from the product. The directory and registry agree on clinician city and ZIP. ZIP areas can overlap counties. A ZIP may include multiple billers and prices. Service addresses, travel distance and appointment availability remain unverified.",
        "evidence_sha256": digest(
            {"manifest": MANIFEST, "centers": CENTERS_SHA, "units": UNITS_SHA}
        ),
        "counts": counts,
        "counties": counties,
    }
