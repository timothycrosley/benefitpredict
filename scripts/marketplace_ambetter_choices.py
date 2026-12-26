"""Private Centene lower bound for services with three distinct billing EINs.

Replay the reviewed participation subset, including the extra Texas exclusions.
Count each service once within a listing, never combine networks, roles, or
places of service. The summary does not retain identifiers or imply independent
ownership, present availability, or a new service.
"""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts import marketplace_rate_overlap as overlap
from scripts.broad_roster import wa
from scripts.marketplace_bcbstx_rates import codes
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

SOURCE = overlap.BASE.parent / "participation-3r17ayzc"
KEY = "plan_id,county,provider,city,role,code,cents,service_codes"


def reviewed():
    path = SOURCE / "manifest.json"
    require(hashfile(path) == overlap.SCREENED, "Screened participation drift")
    m = json.loads(path.read_bytes())
    require(
        m["parent_sha"] == overlap.PIN and len(m["overlap_review"]) == 28,
        "Incomplete parent",
    )
    return {k: v for k, v in m["overlap_review"].items() if k != "KY"}, m["states"]


def count_panel(d):
    """Only process one (state, network, disclosure) in this connection."""
    entries = [
        (code, role, pos)
        for code in codes()
        for role, modifier, places in wa.rules(
            "CPT" if code.isdigit() else "HCPCS", code
        )
        if not modifier
        for pos in places
    ]
    d.execute(
        "create temp table eligible as select unnest(?) code,unnest(?) role,unnest(?) pos",
        list(zip(*entries)),
    )
    # One EIN may recur under many locations, NPIs or display aliases. Conflicting
    # cents within a billing ID and comparable unit cannot support this floor.
    d.execute(f"""create temp table counts as with identities as (
      select distinct plan_id,county,role,code,cents,org,service_codes from decisions
      semi join safe using({KEY}) semi join retained using({KEY})
      where agrees and cents>0 and regexp_full_match(org,'t[0-9]{{9}}')
        and org<>'t000000000' and regexp_full_match(npi,'1[0-9]{{9}}')
    ), places as (
      select *,unnest(string_split(service_codes,',')) pos from identities
    ), consistent as (
      select plan_id,county,code,role,pos,org from places semi join eligible using(code,role,pos)
      group by all having count(distinct cents)=1
    ), by_scope as (
      select plan_id,county,code,role,pos,count(*) billers from consistent group by all
    )
    select plan_id,county,code,max(billers) billers from by_scope group by all""")
    return d.execute(
        "select plan_id,county,code,billers from counts order by all"
    ).fetchall()


def replay(d, key, info, panel, file):
    result = overlap.load_panel(d, key, info)
    require(
        result[1] == panel["disputed_identity_rows"]
        and panel["network"] == info["network"],
        "Replay drift",
    )
    d.execute(
        """create temp table retained as select * from read_parquet(?)
       where network=? and source_sha=? and state=? and year=2027
       and disclosure_level='product' and basis='negotiated' and billing_class='professional'
       and modifier='' and setting='outpatient' and expiration_date>=date '2027-01-01'
       and snapshot<=date '2026-12-25' and directory_date between date '2025-12-25' and date '2026-12-25'
       and cents>0""",
        [str(file), panel["network"], panel["digest"], key[:2]],
    )
    n, units = d.execute(
        "select count(*),count(distinct(plan_id,county,code)) from retained"
    ).fetchone()
    require(
        n == panel["retained"]
        and not d.execute(
            f"from retained anti join safe using({KEY}) limit 1"
        ).fetchone(),
        f"Retention drift {key} {n}/{panel['retained']}",
    )
    rows = count_panel(d)
    require(len(rows) <= units, "Expanded units")
    return {
        "units": units,
        "supported": len(rows),
        "three": [(p, c, code) for p, c, code, count in rows if count >= 3],
    }


def build():
    panels, states = reviewed()
    m = overlap.manifest()
    results = {}
    for key, panel in panels.items():
        state = key[:2]
        file = SOURCE / state / "participation.parquet"
        require(hashfile(file) == states[state]["sha256"], "Participation changed")
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1450MB",
                "temp_directory": "",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d:
            info = m["regional_reviews"][key]
            r = replay(d, key, info, panel, file)
            print(key, r["units"], r["supported"], len(r["three"]), flush=True)
            results[key] = r
    return {
        "source": overlap.SCREENED,
        "panels": results,
        "scope": "At least three billing EINs for one role and POS, professional unmodified negotiated. Ownership not assessed.",
    }


if __name__ == "__main__":
    data = build()
    with reservation(15_000_000) as root:
        path = (
            Path(
                tempfile.mkdtemp(
                    dir=data_directory(root / "reports/national-discovery"),
                    prefix="ambetter-choices-",
                )
            )
            / "summary.json"
        )
        path.write_text(json.dumps(data, separators=(",", ":")))
        print(path, hashfile(path))


REPORT = (
    overlap.ROOT / "reports/national-discovery/ambetter-choices-i6ku7kai/summary.json"
)
PIN = "02d07146ad9c67cd3478c00c5826d2737ce85ef5b9ccc484591eb54fb0674d1f"


def apply(db, path=REPORT):
    """After listing_quality.refresh, credit the floor only on screened panels."""
    if not db.execute(
        "select 1 from sqlite_master where type='table' and name='rate_overlap_hold'"
    ).fetchone():
        return {}
    path = Path(path)
    require(hashfile(path) == PIN, "Choice summary changed")
    report = json.loads(path.read_bytes())
    panels, _ = reviewed()
    require(
        report["source"] == overlap.SCREENED
        and report["panels"].keys() == panels.keys(),
        "Unknown panel",
    )
    return credit(db, report["panels"], panels)


def credit(db, summary, panels):
    from collections import Counter

    targets = set()
    for k, r in summary.items():
        info = panels[k]
        require(r["units"] == r["supported"], "Unexplained service")
        for plan, county, code in r["three"]:
            key = (k[:2], county, plan, info["network"], code, info["digest"])
            require(key not in targets, "Duplicate choice unit")
            targets.add(key)
    # A change to approved product units requires a new aligned summary.
    networks = {(k[:2], info["network"]) for k, info in panels.items()}
    require(len(networks) == len(panels), "Duplicate panel")
    seen = Counter()
    remaining = targets.copy()
    for row in db.execute("""select p.state,p.county,p.plan,p.network,p.code,p.sha,p.price_links from product_unit p
        join rate_overlap_hold h on h.state=p.state and h.county=p.county and h.plan_id=p.plan and h.network=p.network
        where p.price_links>0 and p.basis='negotiated'"""):
        if (row[0], row[3]) not in networks:
            continue
        key = tuple(row[:6])
        seen[key[0], key[3], key[5]] += 1
        require(key not in targets or row[6] >= 3, "Insufficient price links")
        remaining.discard(key)
    require(
        not remaining
        and dict(seen)
        == {
            (k[:2], info["network"], info["digest"]): summary[k]["units"]
            for k, info in panels.items()
        },
        "Unmatched product evidence",
    )
    floors = Counter(row[:4] for row in targets)
    matched = set()
    for (
        state,
        county,
        plan,
        network,
        n,
        old,
        qold,
    ) in db.execute("""select c.state,c.county,c.plan,c.network,c.current_services,
       c.three_negotiated_floor,q.choices from current_basket c join listing_quality q using(state,county,plan)
       join rate_overlap_hold h on h.state=c.state and h.county=c.county and h.plan_id=c.plan and h.network=c.network"""):
        key = (state, county, plan, network)
        if key in floors:
            matched.add(key)
            value = floors[key]
            require(
                value <= n and qold == old and old in (0, value),
                "Invalid billing floor",
            )
    require(matched == floors.keys(), "Missing listing")
    updates = [(v, s, c, p) for (s, c, p, _), v in floors.items()]
    with db:
        for table, column in (
            ("current_basket", "three_negotiated_floor"),
            ("listing_quality", "choices"),
        ):
            result = db.executemany(
                f"update {table} set {column}=? where state=? and county=? and plan=?",
                updates,
            )
            require(result.rowcount == len(updates), "Missing listing")
    return {"units": len(targets), "listings": len(floors), "ownership_verified": False}
