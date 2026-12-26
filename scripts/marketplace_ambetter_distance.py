"""Private Ambetter product-level ZIP references. Does not admit new prices."""

import csv
import gzip
import io
import json
import tempfile
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_choices import overlap, reviewed
from scripts.marketplace_ambetter_ky_expand import SHARED
from scripts.marketplace_ambetter_ky_secondary import DIR
from scripts.marketplace_bcbstx_distance import DAC, DAC_SHA, Hashed, load, name, street
from scripts.marketplace_bcbstx_overlap import role_pos
from scripts.marketplace_in_distance import digest
from scripts.marketplace_wellpoint_distance import PARENT, PART, pinned_view
from scripts.national_distance import US
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

CONFIG = {
    "threads": 1,
    "memory_limit": "290MB",
    "temp_directory": "",
    "preserve_insertion_order": False,
}


def store(label, data):
    packed = gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
    require(len(packed) < 6_000_000, "Cache bound")
    with reservation(6_000_000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="ambetter-distance-" + label + "-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        path = folder / "data.json.gz"
        path.write_bytes(packed)
        print(folder.name, hashfile(path), len(packed), flush=True)


def checked(info):
    folder = Path(info["folder"])
    path = folder / "evidence.json"
    require(hashfile(path) == info["sha256"], "Panel drift")
    return folder, json.loads(path.read_bytes())


def collect(stream, targets):
    rows = csv.reader(stream)
    header = next(rows)
    fields = [
        "Facility Name",
        "org_pac_id",
        "adr_ln_1",
        "adr_ln_2",
        "ln_2_sprs",
        "City/Town",
        "State",
        "ZIP Code",
        "adrs_id",
    ]
    pos = [header.index(f) for f in fields]
    require(header[0] == "NPI", "Unexpected physician file")
    sites = defaultdict(set)
    for row in rows:
        if not row or row[0] not in targets:
            continue
        org, pac, addr, suite, suppressed, city, state, z, site = (row[i] for i in pos)
        if name(org):
            sites[row[0], name(org)].add(
                (
                    pac,
                    state,
                    z[:5],
                    street(city),
                    street(addr),
                    street(suite),
                    site,
                    suppressed.strip(),
                )
            )
    valid = []
    for (npi, org), locations in sites.items():
        if len(locations) != 1:
            continue
        ((pac, state, z, city, address, suite, site, flag),) = locations
        if (
            state in targets[npi]
            and pac
            and site
            and not flag
            and len(z) == 5
            and z.isdigit()
            and city
            and address[:1].isdigit()
        ):
            valid.append((npi, org, state, z, city, address, suite))
    return sorted(valid)


def project():
    targets = defaultdict(set)
    meta = overlap.manifest()["regional_reviews"]
    with duckdb.connect(config=CONFIG) as db:
        for key in reviewed()[0]:
            folder, e = checked(meta[key])
            path = folder / "evidence.parquet"
            require(hashfile(path) == e["files"][path.name], "Changed panel")
            for (n,) in db.execute(
                "select distinct npi::varchar from read_parquet(?)", [str(path)]
            ).fetchall():
                targets[n].add(key[:2])
    with DAC.open("rb") as f:
        raw = Hashed(f)
        with io.TextIOWrapper(
            io.BufferedReader(raw, 512000), encoding="utf-8-sig", newline=""
        ) as stream:
            rows = collect(stream, targets)
        require(raw.sha.hexdigest() == DAC_SHA, "DAC drift")
    print(len(targets), len(rows), flush=True)
    store("dac", {"source": DAC_SHA, "panels": overlap.PIN, "rows": rows})


PROJECTED = (
    "ambetter-distance-dac-dnpjvk3m",
    "b238466f57be9f169463b6ee17f7fa6ac06f5c50bd99034faa41c2dbf19b9295",
)
DIRECTORY = "2026-12-11"


def prepare(db, stack):
    dac = load(PROJECTED)
    require(dac["source"] == DAC_SHA and dac["panels"] == overlap.PIN, "Practice drift")
    require(hashfile(DIR / "evidence.json") == SHARED, "Directory drift")
    files = json.loads((DIR / "evidence.json").read_bytes())["files"]
    for table in ("addresses", "memberships"):
        filename = table + ".parquet"
        pinned_view(db, stack, table, DIR / filename, files[filename])
    db.execute(
        """create temp table dac as select unnest(?) npi,unnest(?) practice,unnest(?) state,
        unnest(?) postal,unnest(?) city,unnest(?) street,unnest(?) suite""",
        list(zip(*dac["rows"], strict=True)),
    )
    # Inspect all retained TX, GA and other panels before selecting a preferred record.
    db.execute("""create temp table candidates as select state,npi,city,postal,
        upper(regexp_replace(trim(street),' +',' ','g')) street,
        upper(regexp_replace(trim(coalesce(suite,'')),' +',' ','g')) suite,plan_set,shard,as_of
        from addresses semi join dac using(state,npi)""")
    db.execute("""create temp table locations as with single_site as (
        select state,npi from candidates group by all having count(distinct(city,postal,street,suite))=1
        ) select distinct state,npi,practice,city,postal,plan_id,shard,as_of
        from candidates semi join single_site using(state,npi)
        join dac using(state,npi,city,postal,street,suite) join memberships using(plan_set)""")


def match(db):
    # Keep ambiguity checks ahead of DAC selection. A conflicting or unlocated
    # witness for the same display and service cannot disappear in a location join.
    db.execute("""create or replace temp table unique_claim as
        select county,provider,city,code,role from witnesses group by all
        having count(distinct (provider_id,npi,org,cents,postal))=1""")
    db.execute("""create or replace temp table located as
      select w.* from witnesses w semi join locations l on l.state=w.state and l.npi=w.npi and l.postal=w.postal and l.city=w.city
          and l.as_of=w.as_of and l.shard=w.shard and l.plan_id=w.plan_id
          and l.practice=regexp_replace(upper(w.provider),'[^A-Z0-9]','','g')
""")
    db.execute("""create or replace temp table resolved as with bill as (
        select org,role,code from witnesses group by all having min(cents)=max(cents)
      ), person as (
        select npi,role,code from witnesses group by all having min(cents)=max(cents) and min(org)=max(org)
      ), shown as (
        select county,provider,city from witnesses group by all having min(provider_id)=max(provider_id) and min(org)=max(org)
      )
      select w.* from located w
      semi join unique_claim using(county,provider,city,role,code)
      semi join bill using(org,role,code) semi join person using(npi,role,code)
      semi join shown using(county,provider,city)
      where regexp_full_match(org,'t[0-9]{9}') and org<>'t000000000'""")


def panel(db, stack, key, p, info):
    st = key[:2]
    folder, e = checked(info)
    require(
        p["digest"] == e["sha256"] and p["network"] == info["network"], "Product drift"
    )
    for table in ("evidence", "identity_map"):
        filename = table + ".parquet"
        pinned_view(db, stack, table, folder / filename, e["files"][filename])
    q = db.execute
    db.execute("drop table if exists witnesses")
    rules = [
        (c, r, s)
        for c, r, s in q(
            "select distinct code,role,service_codes from evidence"
        ).fetchall()
        if "11" in role_pos(c, r, s)
    ]
    q(
        "create or replace temp table office(code varchar,role varchar,service_codes varchar)"
    )
    if rules:
        db.executemany("insert into office values(?,?,?)", rules)
    q(
        """create or replace temp table witnesses as
      select ? as state,e.county,e.plan_id,e.code,i.provider,i.city,e.role,e.service_codes,e.cents,e.as_of,
        e.expires,e.snapshot,e.npi,e.postal,e.shard,i.org,e.provider_id
      from evidence e join identity_map i using(county,provider_id) semi join office using(role,code,service_codes)
      where e.city=i.city and e.negotiation_arrangement='ffs' and e.billing_class='professional'
      and e.modifiers='' and e.setting='outpatient' and e.negotiated_type='negotiated'
      and e.source_sha=? and e.as_of=?::date and e.expires>=date '2027-01-01' and e.cents>0
      and (e.network=? or left(e.plan_id,5)||':'||e.network||':2027'=?)
      """,
        [st, p["digest"], DIRECTORY, p["network"], p["network"]],
    )
    match(db)
    # Screened price table, including extra Texas competition exclusions, supplies
    # the service key, the source and both dates. No county-only transfer.
    q(
        """create or replace temp view screened as select * from participation
      where state='"""
        + st
        + """' and year=2027 and disclosure_level='product'
      and basis='negotiated' and billing_class='professional' and setting='outpatient'
      and modifier='' and cents>0 and expiration_date>=date '2027-01-01'"""
    )
    n = q(
        "select count(*) from screened where source_sha=? and network=?",
        [p["digest"], p["network"]],
    ).fetchall()[0][0]
    require(n == p["retained"], "Changed screened links " + key)
    rows = q(
        """select distinct county,plan_id,code,postal,snapshot::varchar from screened s
      join resolved r using(state,county,plan_id,code,provider,city,role,cents,service_codes,snapshot)
      where s.source_sha=? and s.network=? and s.directory_date=r.as_of and s.expiration_date=r.expires
      order by all""",
        [p["digest"], p["network"]],
    ).fetchall()
    print(key, n, len(rows), flush=True)
    return rows


def extract():
    panels, _ = reviewed()
    meta = overlap.manifest()["regional_reviews"]
    require(hashfile(PART / "manifest.json") == PARENT, "Participation drift")
    m = json.loads((PART / "manifest.json").read_bytes())
    result = {}
    with duckdb.connect(config=CONFIG) as db, ExitStack() as shared:
        prepare(db, shared)
        for st in sorted({k[:2] for k in panels}):
            with ExitStack() as local:
                pinned_view(
                    db,
                    local,
                    "participation",
                    PART / st / "participation.parquet",
                    m["states"][st]["sha256"],
                )
                for key, p in panels.items():
                    if key[:2] != st:
                        continue
                    require(p == m["overlap_review"][key], "Changed panel")
                    result[key] = panel(db, local, key, p, meta[key])
                    for table in ("evidence", "identity_map"):
                        db.execute("drop view " + table)
                db.execute("drop view screened")
                db.execute("drop view participation")
    return result


def save():
    rows = extract()
    centers = {
        c: hashfile(US / "places/centers" / (c + ".json"))
        for c in sorted({r[0] for panel in rows.values() for r in panel})
    }
    store(
        "matched",
        {
            "centers": centers,
            "rows": rows,
            "screen": PARENT,
            "directory": SHARED,
            "projection": PROJECTED[1],
        },
    )


CACHE = (
    "ambetter-distance-matched-yd6cyuu5",
    "70590dceee26803f8c3809ab5f88c9f5d399fd922e0168aa9a4b2c84abb4f633",
)
EXPECTED = {
    "TX": 1055,
    "SC": 578,
    "TN": 418,
    "FL": 376,
    "KS": 357,
    "GA": 312,
    "MI": 285,
    "IL": 271,
    "NC": 227,
    "PA": 168,
    "IA": 136,
    "AL": 133,
    "IN": 126,
    "OK": 126,
    "AR": 120,
    "OH": 95,
    "MO": 85,
    "NE": 85,
    "AZ": 75,
    "LA": 38,
    "MS": 38,
    "NJ": 36,
}
METHOD = "Approximate straight-line miles between Census ZIP area reference points, rounded to 0.1 mile. Same area has no mileage estimate."
SCOPE = "Historical Ambetter negotiated professional rates inferred at product level. Preferred directory and CMS clinician practice addresses agree. The exact service venue, travel distance, appointment availability and current price remain unverified."
LEDGER_SQL = """select state,county,plan,code,network,sha,snapshot,directory_date from product_unit where basis='negotiated' and price_links>0"""


def counts(counties):
    return {
        "counties": len(counties),
        "plan_counties": sum(len(x["plans"]) for x in counties.values()),
        "units": sum(
            len(codes) for x in counties.values() for codes in x["plans"].values()
        ),
        "plans": len({p for x in counties.values() for p in x["plans"]}),
    }


def origin_table(zips, points):
    from scripts.marketplace_in_distance import miles

    require(zips and zips <= points.keys(), "ZIP outside county reference")
    require(
        all(
            len(z) == 5
            and z.isdigit()
            and len(pt) == 2
            and 23 < pt[0] < 50
            and -126 < pt[1] < -66
            for z, pt in points.items()
        ),
        "Invalid ZIP reference",
    )
    table = {
        z: {dst: None if z == dst else miles(pt, points[dst]) for dst in sorted(zips)}
        for z, pt in sorted(points.items())
    }
    require(
        all(v is None or v > 0 for row in table.values() for v in row.values()),
        "Collapsed ZIP distances",
    )
    return table


def payload(state, rows, sources, points):
    counties = {}
    plans = {}
    for county, pid, code, z, tag in rows:
        require(
            pid[5:7] == state and plans.setdefault(pid, tag) == tag,
            "Cross-panel conflict",
        )
        area = counties.setdefault(county, {"plans": {}, "panel_by_plan": {}})
        area["panel_by_plan"][pid] = tag
        area["plans"].setdefault(pid, {}).setdefault(code, set()).add(z)
    for c, area in counties.items():
        used = set()
        for codes in area["plans"].values():
            for code, zips in codes.items():
                used.update(zips)
                codes[code] = sorted(zips)
        area["origins"] = origin_table(used, points[c])
    return {
        "schema": state.lower() + "-zcta-v2",
        "sources": sources,
        "plan_sources": plans,
        "method": METHOD,
        "counts": counts(counties),
        "evidence_sha256": digest([sources, plans]),
        "counties": counties,
    }


def build(inventory):
    data = load(CACHE)
    require(
        data["screen"] == PARENT
        and data["directory"] == SHARED
        and data["projection"] == PROJECTED[1],
        "Ambetter provenance changed",
    )
    panels = reviewed()[0]
    require(data["rows"].keys() == panels.keys(), "Panel scope")
    points = {}
    for c, sha in data["centers"].items():
        path = US / "places/centers" / (c + ".json")
        require(hashfile(path) == sha, "ZIP reference drift")
        points[c] = json.loads(path.read_bytes())
    wanted = set()
    states = defaultdict(list)
    provenance = defaultdict(dict)
    for key, rows in data["rows"].items():
        if not rows:
            continue
        state = key[:2]
        tag = "Ambetter-" + key
        network = panels[key]["network"]
        sha = panels[key]["digest"]
        dates = {r[4] for r in rows}
        require(
            len(dates) == 1 and dates <= {"2026-12-02", "2026-12-03", "2026-12-07"},
            "Unexpected historical snapshots",
        )
        provenance[state][tag] = {
            "source_sha": sha,
            "network": network,
            "snapshot": next(iter(dates)),
            "directory_date": DIRECTORY,
            "scope": SCOPE,
            "evidence_sha256": digest([CACHE[1], key, rows]),
        }
        for county, plan, code, z, snapshot in rows:
            wanted.add((state, county, plan, code, network, sha, snapshot, DIRECTORY))
            states[state].append((county, plan, code, z, tag))
    for row in inventory.execute(LEDGER_SQL):
        wanted.discard(tuple(row))
    require(not wanted, "Unscreened Ambetter units")
    out = {
        state: payload(state, rows, provenance[state], points)
        for state, rows in states.items()
    }
    require(
        {st: p["counts"]["units"] for st, p in out.items()} == EXPECTED,
        "ZIP panel scope changed",
    )
    return out


def merge_state(state, existing, extra):
    require(
        state in {"TX", "IN", "FL"} and extra["schema"] == state.lower() + "-zcta-v2",
        "Wrong ZIP state",
    )
    if state == "TX":
        sources = dict(existing["sources"])
        mapping = dict(existing["plan_sources"])
    else:
        tag = "Indiana" if state == "IN" else "Wellpoint"
        sources = {
            tag: {
                k: existing[k]
                for k in (
                    "source_sha",
                    "snapshot",
                    "directory_date",
                    "scope",
                    "evidence_sha256",
                )
            }
        }
        mapping = {
            pid: tag for item in existing["counties"].values() for pid in item["plans"]
        }
    require(
        mapping.keys().isdisjoint(extra["plan_sources"])
        and sources.keys().isdisjoint(extra["sources"]),
        "Ambetter plan overlap",
    )
    mapping.update(extra["plan_sources"])
    sources.update(extra["sources"])
    merged = {}
    for panel in (existing, extra):
        for county, item in panel["counties"].items():
            area = merged.setdefault(
                county, {"panel_by_plan": {}, "plans": {}, "origins": {}}
            )
            target = item.get("destination")
            for pid, codes in item["plans"].items():
                require(pid[5:7] == state, "Issuer outside state")
                area["panel_by_plan"][pid] = mapping[pid]
                area["plans"][pid] = (
                    {code: [target] for code in codes} if target else codes
                )
            origins = area["origins"]
            require(
                not origins or origins.keys() == item["origins"].keys(),
                "Origin disagreement",
            )
            for z, distances in item["origins"].items():
                combined = origins.setdefault(z, {})
                for dst, d in ({target: distances} if target else distances).items():
                    require(
                        combined.setdefault(dst, d) == d, "Incompatible ZIP reference"
                    )
    totals = counts(merged)
    require(
        totals["units"] == existing["counts"]["units"] + extra["counts"]["units"],
        "Service overlap",
    )
    return {
        "schema": extra["schema"],
        "sources": sources,
        "plan_sources": mapping,
        "method": METHOD,
        "counts": totals,
        "evidence_sha256": digest([sources, mapping]),
        "counties": merged,
    }
