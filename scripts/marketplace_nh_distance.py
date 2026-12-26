"""Private NH Anthem ZIP references with separate professional and facility scope."""

import json
from collections import Counter, defaultdict

import duckdb

from scripts.broad_roster import wa
from scripts.marketplace_in_distance import digest, miles
from scripts.marketplace_multipart import PARTS
from scripts.marketplace_nh_competing import PINS
from scripts.national_distance import US
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

REPORTS = ROOT / "reports/national-discovery"
BUNDLE = REPORTS / "multipart-u2nbfuw5"
BASE = (
    ROOT / "staging/national-coverage/participation-zwptuwcg/NH/participation.parquet"
)
FACILITY = REPORTS / "outpatient-nr_rpkeh/NH.parquet"
REGISTRY = "f9a8fb975e68a1ec8a18a01059fdfb1afd02a649e273101bb8d524cdaac6a9f7"
CENTERS = "0874738519f78cb57299a143571010a564a846228e97666eb49a327e71890bd6"


def load(db):
    evidence = BUNDLE / "evidence.json"
    require(
        tuple(hashfile(p) for p in (BASE, FACILITY, evidence)) == PINS[:3],
        "NH source changed",
    )
    meta = json.loads(evidence.read_bytes())
    require([r["digest"] for r in meta["routes"]] == PARTS, "NH route change")
    for path, name in ((BASE, "p"), (FACILITY, "f"), (BUNDLE / "review.parquet", "v")):
        db.read_parquet(path).create_view(name)
    require(
        hashfile(BUNDLE / "review.parquet") == meta["hashes"]["review.parquet"],
        "Review drift",
    )
    for table in ("practices", "supported", "roster"):
        paths = []
        for sha in PARTS:
            rel = sha + "/" + table + ".parquet"
            require(hashfile(BUNDLE / rel) == meta["hashes"][rel], "Part changed")
            paths.append(str(BUNDLE / rel))
        db.read_parquet(paths, filename=True).create_view(table + "_src")
        db.execute(f"""create view {table} as select * exclude(filename),
          split_part(filename,'/',-2) part from {table}_src""")
    db.execute(
        """create temp table registry as select npi,kind,county,city,postal,organization from read_parquet(?) where state='NH'
 and npi in (select npi from supported union select billing_npi from supported union select npi from f where in_basket)
 order by all""",
        [str(REG / "registry.parquet")],
    )
    require(
        digest(db.execute("from registry order by all").fetchall()) == REGISTRY,
        "NH practice drift",
    )
    require(
        db.execute(
            """select count(*),count(distinct (county,plan_id,code)) from p
       where state='NH' and year=2027 and plan_id in (from unnest(?)) and source_sha in (from unnest(?))
        and snapshot=date '2026-12-01' and directory_date=date '2026-12-17'
        and modifier='' and setting='outpatient' and disclosure_level='plan'""",
            [meta["plans"], PARTS],
        ).fetchone()
        == (2412, 1908),
        "NH direct evidence",
    )


def professional(db):
    # Local practice IDs can repeat between parts. The original pair must
    # survive both the multipart review and the exact participation join.
    db.execute("""create temp view links as
      select distinct p.*,s.org,s.part,s.provider_id,s.billing_npi,s.npi,a.postal,
        coalesce(a.postal=b.postal and upper(trim(a.city))=p.city and upper(trim(b.city))=p.city
          and s.org='n'||upper(trim(b.organization)) and len(r.billing_npis)=1
          and list_contains(r.billing_npis,s.billing_npi) and list_contains(r.roster_npis,s.npi)
          and s.provider_group_id is not null,false) valid
      from supported s join practices pr using(part,county,provider_id,org)
      join roster r using(part,county,provider_id)
      join p using(county,plan_id,network,code,basis,role,modifier,cents,snapshot,source_sha,provider,city)
      semi join v using(plan_id,network,county,code,role,modifier,basis,cents,source_sha,org,provider,city,npi,billing_npi)
      left join registry a on a.npi=s.npi and a.county=s.county and a.kind='1'
      left join registry b on b.npi=s.billing_npi and b.county=s.county and b.kind='2'
      where s.part=p.source_sha and p.billing_class='professional' and p.basis='fee schedule'
        and s.tier='PARTICIPATING' and s.last_updated_on=p.directory_date""")
    require(
        db.execute("""select count(distinct (county,plan_id,code,provider,city,role,cents)),
        count(distinct (county,plan_id,code)) from links""").fetchone()
        == (2328, 1824),
        "Incomplete NH professional evidence",
    )
    return db.execute("""with safe as (
       select county,provider,city from links group by all having bool_and(valid)
         and count(distinct(part,provider_id,org,billing_npi,postal))=1)
       select distinct county,plan_id,code,postal,'professional fee schedule'
       from links semi join safe using(county,provider,city)""").fetchall()


def facilities(db):
    rows = db.execute("""select distinct p.county,p.plan_id,p.code,f.postal,p.basis,p.provider,
        r.organization,f.npi,f.ccn,f.street
       from f join p using(plan_id,county,network,code,basis,cents,source_sha,city,billing_class,snapshot)
       join registry r on r.npi=f.npi and r.kind='2' and r.city=f.city and r.postal=f.postal and r.county=f.county
       where p.billing_class='institutional' and p.basis in ('fee schedule','negotiated')
        and f.tier='PARTICIPATING' and f.last_updated_on=p.directory_date and f.in_basket and f.evidence='exact'
        and f.setting='outpatient' and f.modifiers='' and f.service_codes='22'
        and f.expiration_date='9999-12-31' and f.negotiation_arrangement='ffs'""").fetchall()
    require(
        len(rows) == 84
        and len({r[7:] for r in rows}) == 1
        and all(r[5] == wa.web.tidy_name(r[6]) and all(r[7:]) for r in rows),
        "Ambiguous facility",
    )
    return [(c, p, k, z, "facility " + basis) for c, p, k, z, basis, *_ in rows]


def assemble(rows, points):
    dest = defaultdict(set)
    components = {}
    for c, plan, code, z, component in rows:
        key = (c, plan, code)
        require(z in points.get(c, {}), "Unknown ZIP reference")
        require(
            components.setdefault(key, component) == component,
            "Ambiguous price component",
        )
        dest[key].add(z)
    counts = Counter()
    counties = {}
    local = defaultdict(set)
    for key, zips in sorted(dest.items()):
        c, plan, code = key
        data = counties.setdefault(c, {"plans": {}, "components": {}})
        data["plans"].setdefault(plan, {})[code] = sorted(zips)
        data["components"].setdefault(plan, {})[code] = components[key]
        local[c].update(zips)
        counts["multiple_destinations"] += int(len(zips) > 1)
        counts["origin_units"] += len(points[c])
        counts["unit_destinations"] += len(zips)
        counts["origin_unit_destinations"] += len(points[c]) * len(zips)
    uses = Counter()
    for c, data in counties.items():
        uses.update(points[c].keys())
        data["origins"] = {
            z: {
                target: None if z == target else miles(pt, points[c][target])
                for target in sorted(local[c])
            }
            for z, pt in sorted(points[c].items())
        }
    counts.update(
        counties=len(counties),
        units=len(dest),
        plan_counties=sum(len(d["plans"]) for d in counties.values()),
        unique_origins=len(uses),
        county_origins=sum(uses.values()),
        shared_origins=sum(v > 1 for v in uses.values()),
        destinations=len(set().union(*local.values())),
        same_area_units=counts["unit_destinations"],
    )
    return counties, dict(counts), dict(Counter(components.values()))


LEDGER_SQL = """select state,county,plan,network,code,billing_class,basis,sha,price_links,snapshot,directory_date
 from verified_unit where state='NH' and plan like '96751NH%'"""


def verify_units(inventory, db):
    # Match the full input, including the 108 units without a ZIP proxy.
    actual = Counter(tuple(r) for r in inventory.execute(LEDGER_SQL).fetchall())
    expected = Counter(
        db.execute("""select state,county,plan_id,network,code,billing_class,basis,source_sha,
        count(*),min(snapshot)::varchar,min(directory_date)::varchar from p
        where year=2027 and disclosure_level='plan' group by all""").fetchall()
    )
    require(actual == expected, "NH verified unit ledger mismatch")


def build(inventory=None):
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "120MB", "temp_directory": ""}
    ) as db:
        load(db)
        if inventory is not None:
            verify_units(inventory, db)
        rows = professional(db) + facilities(db)
    paths = {r[0]: US / "places/centers" / (r[0] + ".json") for r in rows}
    require(
        digest({c: hashfile(p) for c, p in paths.items()}) == CENTERS,
        "Changed ZIP origins",
    )
    counties, counts, components = assemble(
        rows, {c: json.loads(p.read_bytes()) for c, p in paths.items()}
    )
    require(
        counts["plan_counties"] == 84
        and components
        == {
            "professional fee schedule": 1716,
            "facility negotiated": 72,
            "facility fee schedule": 12,
        },
        "NH scope change",
    )
    return {
        "schema": "nh-zcta-v1",
        "source_sha": PINS[0],
        "snapshot": "2026-12-01",
        "directory_date": "2026-12-17",
        "method": "Approximate straight-line miles between Census ZIP area reference points, rounded to 0.1 mile. Same area has no mileage estimate.",
        "scope": "Historical Anthem amounts. Professional fees and outpatient facility rates are separate. Billing and clinician city disagreements are excluded. ZIP areas do not verify travel distance or appointment availability.",
        "counts": counts,
        "component_counts": components,
        "counties": counties,
        "evidence_sha256": digest(
            {
                "sources": PINS[:3],
                "registry": REGISTRY,
                "centers": CENTERS,
                "units": sorted(rows),
            }
        ),
    }
