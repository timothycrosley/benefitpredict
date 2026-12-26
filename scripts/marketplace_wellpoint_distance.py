"""Private Wellpoint ZIP-area proxy. Never associate a rate with a display label alone."""

import gzip
import hashlib
import json
import os
import tempfile
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

import duckdb

from scripts.marketplace_in_distance import digest, miles
from scripts.marketplace_wellpoint_overlap import PINS
from scripts.national_distance import US
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BASE = ROOT / "staging/national-coverage"
REPORTS = ROOT / "reports/national-discovery"
PART = BASE / "participation-zwptuwcg"
BILLING = BASE / "billing-9m63lff2"
PARENT = "1bc148317a812c8abc0d7896eaf41841260de1a5d7667152861900d936721c69"
PRIVATE = {
    "TX": "f19510c826009ad1d1aabbb54727cb8f7cb4c76a9c2f1e30a5ea01cd35e604da",
    "FL": "b91b46929f809a5f44ac54d5fc1844db7544f9b6ea3721e0b5f4b3d0bbefcd73",
}
SCOPE = {
    "TX": ("47501", 21, 714, 53949, 633423, 903),
    "FL": ("44228", 13, 416, 35087, 236327, 377),
}
CACHE = {
    "TX": (
        "wellpoint-distance-TX-nj6qztbf",
        "511a47157a81cd3906e9b88ad7f6bd94392f40b796815652fcad3336a3ab36e6",
    ),
    "FL": (
        "wellpoint-distance-FL-z7clxodo",
        "a7269c62d267d6945f7a626b61e56757bea6592638d11c52a0a35f69ede3b6c0",
    ),
}
SNAPSHOT = "2026-12-01"
DIRECTORY = "2026-12-17"


def pinned_view(db, stack, name, path, pin):
    # DuckDB reuses these small in-memory Parquets after digest verification.
    require(path.stat().st_size < 8_000_000, "Oversize panel")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == pin, "Wellpoint file drift: " + name)
    fd = os.memfd_create(name)
    stack.callback(os.close, fd)
    require(os.write(fd, raw) == len(raw), "Truncated memory image")
    db.read_parquet(f"/proc/self/fd/{fd}").create_view(name)


def attach(db, stack, state):
    meta = PART / "manifest.json"
    folder = BILLING / "private" / state
    file = folder / "evidence.json"
    require(
        hashfile(meta) == PARENT and hashfile(file) == PRIVATE[state],
        "Wellpoint source drift",
    )
    m = json.loads(meta.read_bytes())
    billing = json.loads(file.read_bytes())
    source, _, support, people, _ = PINS[state]
    require(
        billing["route"]["digest"] == source and billing["route"]["state"] == state,
        "Fee panel",
    )
    (block,) = m["fee_blocks"][state]
    for view, path, pin in [
        (
            "support",
            REPORTS / "billing-directory-lcqaf3uw" / (state + ".parquet"),
            support,
        ),
        ("people", BILLING / state / "providers.parquet", people),
        ("roster", folder / "roster.parquet", billing["files"]["roster.parquet"]),
        (
            "participation",
            PART / state / "participation.parquet",
            m["states"][state]["sha256"],
        ),
        ("rejected", REPORTS / block[0], block[1]),
    ]:
        pinned_view(db, stack, view, path, pin)
    return billing["route"]


def registry(db, state):
    # Restrict the parquet scan by state before projecting the supported NPIs.
    db.execute(
        """create temp table registry as
      select npi,kind,county,postal,upper(trim(city)) city,upper(trim(organization)) organization
      from read_parquet(?) where state=? and npi in
      (select distinct npi from support union select distinct billing_npi from support)""",
        [str(REG / "registry.parquet"), state],
    )
    rows = db.execute("select * from registry order by all").fetchall()
    require(len(rows) == len({r[0] for r in rows}), "Ambiguous registry identifiers")
    return digest(rows)


def identities(db):
    # The original support preserves the exact rendering/billing pair and group.
    # The two roster arrays are corroboration only. Never cross join them.
    db.execute("""create temp table locations as
        with witnesses as (select distinct county,provider_id,npi,billing_npi,org,provider_group_id from support),
        linked as (
        select w.*,p.provider,p.city,a.postal,
            coalesce(w.provider_group_id is not null and
                a.kind='1' and b.kind='2' and a.county=w.county and b.county=w.county
                and a.city=upper(trim(p.city)) and b.city=a.city and a.postal=b.postal
                and regexp_full_match(a.postal,'[0-9]{5}')
                and w.org='n'||b.organization
                and list_contains(r.roster_npis,w.npi) and list_contains(r.billing_npis,w.billing_npi)
                and len(r.billing_npis)=1,false) valid
        from witnesses w left join people p using(county,provider_id)
        left join roster r using(county,provider_id)
        left join registry a on a.npi=w.npi
        left join registry b on b.npi=w.billing_npi)
        select county,provider,city,min(provider_id) provider_id,min(postal) postal,
          bool_and(valid) and count(distinct (provider_id,org,billing_npi,postal))=1 as usable
        from linked group by county,provider,city""")
    require(
        not db.execute("""select 1 from locations where provider is null or city is null
        or provider_id is null limit 1""").fetchone(),
        "Missing display mapping",
    )


def screen(db, state, route):
    source = PINS[state][0]
    issuer, plans, offers, units, links, blocks = SCOPE[state]
    db.execute(
        """create temp table direct as select county,plan_id,network,provider,city,role,code,cents
        from participation where state=? and year=2027 and source_sha=? and billing_class='professional'
        and setting='outpatient' and disclosure_level='plan' and basis='fee schedule' and modifier=''
        and snapshot=?::date and directory_date=?::date and plan_id in (from unnest(?)) and starts_with(plan_id,?)""",
        [state, source, SNAPSHOT, DIRECTORY, route["plans"], issuer + state],
    )
    require(
        db.execute("""select count(distinct plan_id),count(distinct(plan_id,county)),
        count(distinct(plan_id,county,code)),count(*) from direct""").fetchone()
        == (plans, offers, units, links),
        "Post-hold fee set changed",
    )
    require(
        db.execute("select count(*) from rejected").fetchone() == (blocks,)
        and not db.execute(
            """select 1 from direct semi join rejected using(county,plan_id,network,provider,city,role,code,cents) limit 1"""
        ).fetchone(),
        "Rejected price reappeared",
    )
    # Keep only exact post-rejection links. A mismatched location suppresses
    # the whole display practice even if a different clinician might qualify.
    db.execute("""create temp table eligible as
        select d.county,d.plan_id,d.network,d.code,d.role,d.cents,l.provider_id,l.postal
        from direct d join locations l using(county,provider,city) where l.usable""")
    count = db.execute("select count(*) from eligible").fetchone()[0]
    require(0 < count <= links, "No corroborated practices")
    db.execute(
        """create temp table mapped as select * from eligible semi join
        (from support where tier='PARTICIPATING' and basis='fee schedule' and modifier=''
        and snapshot=?::date and last_updated_on=?::date and source_sha=?) s
        using(county,plan_id,network,code,role,cents,provider_id)""",
        [SNAPSHOT, DIRECTORY, source],
    )
    require(
        db.execute("select count(*) from mapped").fetchone() == (count,),
        "Missing exact fee support",
    )
    return links, count


def extract(state):
    config = {
        "threads": 1,
        "memory_limit": "480MB",
        "temp_directory": "",
        "preserve_insertion_order": False,
    }
    with duckdb.connect(config=config) as db, ExitStack() as stack:
        route = attach(db, stack, state)
        reg = registry(db, state)
        identities(db)
        original, matched = screen(db, state, route)
        # Preserve every supported ZIP but avoid duplicating identical lists
        # across plans. Each unit still indexes its own list.
        rows = db.execute("""select county,plan_id,code,list(distinct postal order by postal)
            from mapped group by all order by 1,2,3""").fetchall()
        tallies = db.execute(
            "select usable,count(*) from locations group by all order by 1"
        ).fetchall()
    choices = {}
    bindings = {}
    for county, plan, code, zips in rows:
        bindings.setdefault(county, {}).setdefault(plan, {})[code] = choices.setdefault(
            tuple(zips), len(choices)
        )
    files = {c: US / "places/centers" / (c + ".json") for c in bindings}
    return {
        "state": state,
        "source_sha": route["digest"],
        "participation": PARENT,
        "registry_projection": reg,
        "display_counts": tallies,
        "parent_links": original,
        "retained_links": matched,
        "bindings": bindings,
        "sets": list(choices),
        "centers": {c: hashfile(f) for c, f in files.items()},
    }


def assemble(data, points):
    counties = {}
    uses = Counter()
    counts = Counter()
    unique = set()
    for county, plans in data["bindings"].items():
        origins = points[county]
        for z, point in origins.items():
            require(
                len(z) == 5
                and z.isdigit()
                and len(point) == 2
                and 23 < point[0] < 38
                and -108 < point[1] < -79,
                "Malformed origin",
            )
        catalog = {}
        local = set()
        for plan, services in plans.items():
            catalog[plan] = {}
            for code, i in services.items():
                targets = data["sets"][i]
                require(
                    targets and set(targets) <= origins.keys(),
                    "Missing destination point",
                )
                local.update(targets)
                catalog[plan][code] = targets
                counts["units"] += 1
                counts["multiple_destinations"] += int(len(targets) > 1)
                counts["unit_destinations"] += len(targets)
                counts["origin_units"] += len(origins)
                counts["origin_unit_destinations"] += len(origins) * len(targets)
        unique.update(local)
        uses.update(origins.keys())
        matrix = {
            z: {
                target: None if target == z else miles(pt, origins[target])
                for target in sorted(local)
            }
            for z, pt in sorted(origins.items())
        }
        require(
            all(v is None or v > 0 for r in matrix.values() for v in r.values()),
            "Unresolved ZIP points",
        )
        counties[county] = {"plans": catalog, "origins": matrix}
    counts.update(
        counties=len(counties),
        plan_counties=sum(map(len, data["bindings"].values())),
        county_origins=sum(uses.values()),
        unique_origins=len(uses),
        shared_origins=sum(n > 1 for n in uses.values()),
        destinations=len(unique),
        same_area_units=counts["unit_destinations"],
    )
    return counties, dict(counts)


def payload(data):
    st = data["state"]
    require(
        data["source_sha"] == PINS[st][0] and data["participation"] == PARENT,
        "Source mismatch",
    )
    points = {}
    for c, pin in data["centers"].items():
        path = US / "places/centers" / (c + ".json")
        require(hashfile(path) == pin, "ZIP reference changed")
        points[c] = json.loads(path.read_bytes())
    counties, counts = assemble(data, points)
    _, plans, offers, units, links, _ = SCOPE[st]
    require(
        data["parent_links"] == links
        and 0 < data["retained_links"] <= links
        and 0 < counts["units"] <= units
        and 0 < counts["plan_counties"] <= offers
        and len({pid for c in counties.values() for pid in c["plans"]}) == plans,
        "Out-of-scope Wellpoint ZIPs",
    )
    return {
        "schema": st.lower() + "-zcta-v1",
        "source_sha": data["source_sha"],
        "snapshot": SNAPSHOT,
        "directory_date": DIRECTORY,
        "evidence_sha256": digest(data),
        "counties": counties,
        "counts": counts,
        "method": "Approximate straight-line miles between Census ZIP area reference points, rounded to 0.1 mile. Same area has no mileage estimate.",
        "scope": "Historical Wellpoint professional fee schedules. Clinician and billing ZIP areas agree. Multiple practices may share an area. Service addresses, travel distance and appointment availability remain unverified.",
    }


def build(state):
    folder, sha = CACHE[state]
    path = REPORTS / folder / "units.json.gz"
    require(hashfile(path) == sha, "Wellpoint ZIP cache changed")
    data = json.loads(gzip.decompress(path.read_bytes()))
    require(data["state"] == state, "State mismatch")
    return payload(data)


def save(state):
    data = extract(state)
    packed = gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
    require(len(packed) < 2_000_000, "Cache limit")
    with reservation(2_000_000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="wellpoint-distance-" + state + "-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        path = folder / "units.json.gz"
        path.write_bytes(packed)
        print(
            folder.name,
            hashfile(path),
            len(packed),
            data["display_counts"],
            data["parent_links"],
            data["retained_links"],
            flush=True,
        )
    print(payload(data)["counts"], flush=True)
