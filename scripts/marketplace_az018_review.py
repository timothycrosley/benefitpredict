"""Private historical AZ018 product observations. No direct coverage or patient quotes.

The caller owns the SSD reservation. The directory projection and typed
conflict replay are reproducible with tests/benchmark_marketplace_az018.py.
"""

import json
import re
from collections import Counter
from pathlib import Path

import duckdb

from scripts.broad_roster import wa
from scripts.marketplace_oscar_choices import PIN as PARENT
from scripts.marketplace_oscar_ga_hold import isolated
from scripts.marketplace_oscar_overlap import checked, load
from scripts.marketplace_oscar_residual import PINS
from scripts.marketplace_oscar_tx import PLAN_HASH, PLANS, plans
from scripts.marketplace_service_index import load as load_rows
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

BASE = ROOT / "reports/national-coordination/integration"
PROOF = BASE / "az018-reviewed-aa_7gntl"
PIN = "9f6aa688e73085797459221883194e51a1b6f2db0f407b85f13c244dcc7fc123"
PROJECTION = BASE / "az018-proof-2sbt5m4q"
PROJECTION_SHA = "5529ec1af1fdc621212d4f59387ebb5241021ef22194b4dabc26076d2039c022"
INPUT = ROOT / "reports/national-discovery/oscar-az-kyyh8acg"
PLAN = "13877AZ0070086"
NETWORK = "049d7657937232bfbfe7"
SHA = "182cdab87cd85cdb2cb2dabd7589c0c42d7fd669cff506eadcbe5f6c2621cc7f"
NAME = "Buena Salud Bronce Simple Para Diabetes con Dental + Vision para Adultos"
COUNTS = {"04013": (1453, 47), "04019": (160, 30), "04021": (123, 29), "04023": (3, 3)}
SNAPSHOT = "2026-12-01"


def eligible_places(code, role, raw):
    """Keep only the explicit subset compatible with this service and role."""
    if not re.fullmatch(r"[0-9]{2}(,[0-9]{2})*", raw or ""):
        return ()
    allowed = {
        p
        for r, mod, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code)
        if role == r and not mod
        for p in places
    }
    return tuple(sorted(allowed.intersection(raw.split(","))))


def validate(proof, projection, meta):
    require(
        proof["private"]
        and proof["credit"] == 0
        and proof["projection"] == PROJECTION_SHA
        and proof["meta"] == PINS["AZ018"][0]
        and meta["products"] == [PLAN[:10]]
        and meta["group"] == "accepted"
        and not meta["hold"]
        and meta["sha256"] == proof["source"] == SHA
        and meta["network"] == proof["network"] == NETWORK
        and meta["plan_file"] == proof["issuer_plan_hash"] == PLAN_HASH
        and (projection["shard"], projection["digest"])
        == (meta["directory"][0], meta["directory"][2]),
        "AZ018 provenance mismatch",
    )
    require(
        proof["year"] == 2027
        and proof["plan"] == PLAN
        and proof["catalog_title"] == NAME
        and proof["issuer_title"] == NAME.replace("Vision", "Visión")
        and proof["summary"]
        == "https://www.hioscar.com/hx/sbc?state=az&year=2027&hios=" + PLAN + "-01"
        and all(
            projection[k] == proof[k]
            for k in (
                "plan",
                "network",
                "year",
                "source",
                "issuer_title",
                "catalog_title",
                "summary",
                "meta",
                "issuer_plan_hash",
            )
        ),
        "AZ018 design mismatch",
    )


def evidence(d):
    proof = json.loads(checked(PROOF / "proof.json", PIN))
    projection = json.loads(checked(PROJECTION / "proof.json", PROJECTION_SHA))
    meta = json.loads(checked(INPUT / "AZ018-evidence.json", PINS["AZ018"][0]))
    validate(proof, projection, meta)
    data = json.loads(checked(PLANS, PLAN_HASH))
    require(
        plans(data, PLAN[:10]).get(PLAN) == proof["issuer_title"]
        and [
            p["summary_url"]
            for p in data
            if p["plan_id"] == PLAN and 2027 in p["years"]
        ]
        == [proof["summary"]],
        "AZ018 issuer title drift",
    )
    load(
        d,
        "catalog",
        Path(meta["stage"]) / "plans.parquet",
        meta["candidate"]["plans.parquet"],
    )
    counties = d.execute(
        """select county,name,network,network_name,evidence from catalog
        where year=2027 and plan_id=? order by county""",
        [PLAN],
    ).fetchall()
    require(
        counties
        == [
            (c, NAME, NETWORK, "Individual Arizona", "network-name match")
            for c in sorted(COUNTS)
        ],
        "AZ018 market drift",
    )
    load(d, "witness", PROOF / "witness.parquet", proof["sha256"])
    load_rows(
        d,
        "directory",
        "line npi postal city day",
        json.loads(checked(PROJECTION / "rows.json", projection["row_sha"])),
    )
    d.execute(
        """create table explicit as from witness where safe and strict_ok and service_codes<>'CSTM-00'"""
    )
    require(
        not d.execute(
            """select 1 from explicit where not coalesce(
         agrees and plan_id=? and setting='both' and modifiers='' and billing_class='professional'
         and negotiation_arrangement='ffs' and negotiated_type='negotiated' and cents>0
         and expires>=date '2027-01-01' and as_of between date '2025-12-25' and date '2026-12-25'
         and regexp_full_match(npi,'1[0-9]{9}'),false) limit 1""",
            [PLAN],
        ).fetchall(),
        "AZ018 invalid terms",
    )
    require(
        not d.execute("""select 1 from explicit e anti join directory a on e.npi=a.npi
         and e.city=a.city and e.postal=a.postal and e.as_of=a.day::date
         and e.source_line=a.line::int limit 1""").fetchall(),
        "AZ018 directory mismatch",
    )
    rows = Counter()
    for (
        county,
        code,
        role,
        pos,
        n,
    ) in d.execute("""select county,code,role,service_codes,count(*)
           from explicit group by all""").fetchall():
        allowed = eligible_places(code, role, pos)
        require(allowed, "AZ018 role or POS drift")
        rows[county, code, role, ",".join(allowed)] += n
    return rows


def review(db):
    """Refresh only the private, historical observation table."""
    isolated(db)
    row = db.execute(
        "select version from imported where name='participation'"
    ).fetchone()
    if not row or hashfile(Path(row[0]) / "manifest.json") != PARENT:
        db.execute("drop table if exists az018_review")
        return None
    rows = db.execute(
        """select county,network,current_services,direct,inferred_product
        from current_basket where state='AZ' and plan=? and canonical_plan=? order by county""",
        [PLAN, PLAN],
    ).fetchall()
    require(
        rows == [(c, NETWORK, 0, 0, 0) for c in sorted(COUNTS)],
        "AZ018 overlaps current candidate",
    )
    with duckdb.connect(
        config={"threads": 1, "max_temp_directory_size": "0GB", "memory_limit": "180MB"}
    ) as d:
        verified = evidence(d)
    counts = {
        c: (
            sum(n for (county, *_), n in verified.items() if c == county),
            len({code for county, code, _, _ in verified if county == c}),
        )
        for c, *_ in verified
    }
    require(counts == COUNTS, "AZ018 evidence count drift")
    db.execute("savepoint refresh_az018")
    try:
        db.execute("drop table if exists az018_review")
        db.execute("""create table az018_review(state text,plan text,county text,network text,code text,
            role text,pos text,source_sha text,snapshot text,links integer not null,
            primary key(state,plan,county,network,code,role,pos,source_sha)) without rowid""")
        db.executemany(
            "insert into az018_review values('AZ',?,?,?,?,?,?,?,?,?)",
            [
                (PLAN, c, NETWORK, code, role, pos, SHA, SNAPSHOT, n)
                for (c, code, role, pos), n in sorted(verified.items())
            ],
        )
    except Exception:
        db.execute("rollback to refresh_az018")
        raise
    finally:
        db.execute("release refresh_az018")
    return {
        "private": True,
        "plan": PLAN,
        "sha": PIN,
        "projection_sha": PROJECTION_SHA,
        "source_sha": SHA,
        "scope": "Historical product disclosure with exact 2027 directory ID and explicit role-compatible POS. Site and current price unverified.",
        "snapshot": SNAPSHOT,
        "links": sum(verified.values()),
        "units": sum(x[1] for x in counts.values()),
        "listings": len(counts),
        "verified_gains": 0,
    }
