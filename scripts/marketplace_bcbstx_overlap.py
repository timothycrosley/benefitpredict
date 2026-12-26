"""BCBSTX retrospective product evidence conflict report. Does not modify origin."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_roster import wa
from scripts.marketplace_bcbstx import PANELS
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

META = ROOT / "reports/national-discovery/bcbstx-verification-zmmeva7g"
BASE = (
    ROOT / "staging/national-coverage/participation-3r17ayzc/TX/participation.parquet"
)
PIN = "037a4ba57ec2b375eb34d44410cd69a63901be1f98500b493fb9c22b9d850a73"
PANELS_SHA = {
    "BFT": "9e6baaa16db0d6dd3b6183f4141b1003b722c502f89a355682d7ea8554b14e89",
    "BAV": "c3ecaeecdbae71e2179c9a6be789f4406bd05a4df908d0b1e6b1ec4fcc9b7164",
}


def role_pos(code, role, listed):
    return sorted(
        set(listed.split(","))
        & {
            p
            for r, m, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code)
            if r == role and not m
            for p in places
        }
    )


def prepare(tag):
    p = META / f"{tag}-evidence.json"
    require(hashfile(p) == PANELS_SHA[tag] and hashfile(BASE) == PIN, "Parent change")
    e = json.loads(p.read_bytes())
    src = Path(e["source"])
    meta = json.loads((src / "evidence.json").read_bytes())
    _, _, header, network, sha = PANELS[tag]
    require(
        e["network"] == network
        and meta["inputs"]["network"] == header
        and src.name == meta["inputs"]["digest"] == sha,
        "Network source drift",
    )
    require(
        all(hashfile(META / k) == v for k, v in e["files"].items())
        and all(hashfile(src / k) == v for k, v in meta["hashes"].items()),
        "Retained evidence drift",
    )
    people = STAGE / "TX/providers.parquet"
    require(hashfile(people) == e["release"]["providers.parquet"], "Provider drift")
    db = duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "1200MB",
            "max_temp_directory_size": "0GB",
            "preserve_insertion_order": False,
        }
    )
    for t in ("providers", "rates", "rate_providers", "held"):
        db.read_parquet(str(src / f"{t}.parquet")).create_view(t)
    for t in ("supported", "catalog"):
        db.read_parquet(str(META / f"{tag}-{t}.parquet")).create_view(t)
    db.read_parquet(str(BASE)).create_view("original")
    db.read_parquet(str(people)).create_view("people")
    q = db.execute
    q("set enable_progress_bar=false")
    q(
        "create temp table rules(code varchar,role varchar,service_codes varchar,scope varchar[])"
    )
    db.executemany(
        "insert into rules values (?,?,?,?)",
        [
            (code, role, pos, role_pos(code, role, pos))
            for code, role, pos in q(
                "select distinct code,role,service_codes from supported"
            ).fetchall()
        ],
    )
    require(
        not q("select 1 from rules where len(scope)=0 limit 1").fetchall(),
        "Missing role POS",
    )
    q("""create temp table selected as
        select cast(npi as bigint) npi,cast(replace(tin,'-','') as integer) bill,provider_group_id
        from providers semi join (select distinct cast(npi as varchar) npi from supported) using(npi)
        where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')""")
    q("""create temp table needed as select distinct s.*,bill,scope from supported s
         join selected using(npi,provider_group_id) join rules using(code,role,service_codes)""")
    require(
        q("select count(*) from needed").fetchone()
        == q("select count(*) from supported").fetchone(),
        "Ambiguous billing identity",
    )
    print(tag, "selected", q("select count(*) from selected").fetchone(), flush=True)
    q("""create temp table valid as select rate_group_id,billing_code code,service_codes places,
        cast(round(negotiated_rate*100) as bigint) other_cents,expiration_date::date expires, billing_code_type kind
        from rates where billing_class='professional' and negotiation_arrangement='ffs' and negotiated_type='negotiated' and setting='outpatient' and modifiers=''
        and try_cast(expiration_date as date)>=date '2027-01-01' and billing_code_type in ('CPT','HCPCS')
        and isfinite(negotiated_rate) and negotiated_rate>0 and abs(negotiated_rate*100-round(negotiated_rate*100))<1e-7""")
    q(
        """create temp table links as from rate_providers semi join valid using(rate_group_id)"""
    )
    return db


def conflicts(db):
    q = db.execute
    # Partition the join across NPIs to avoid scratch files.
    sql = """select distinct n.* exclude(bill),s.provider_group_id other_gid,v.rate_group_id other_rate,
          v.places,v.other_cents,v.expires other_expiry,v.kind,list_intersect(n.scope,string_split(v.places,',')) overlapping
          from (from selected where hash(npi)%16=?) s join needed n using(npi,bill)
          join links l on l.provider_group_id=s.provider_group_id
          join valid v on v.rate_group_id=l.rate_group_id and v.code=n.code
          where v.other_cents<>n.cents and list_has_any(n.scope,string_split(v.places,','))"""
    for i in range(16):
        q(("insert into overlap " if i else "create table overlap as ") + sql, [i])
    print(
        q(
            "select count(*),count(distinct(npi,code)),count(distinct county),count(*) filter(provider_group_id=other_gid) from overlap"
        ).fetchone(),
        flush=True,
    )


def attach(db, tag):
    q = db.execute
    _, _, _, network, sha = PANELS[tag]
    q("""create temp table disputed as select distinct o.county,v.provider,v.city,o.code,o.role,o.cents,o.service_codes,
     o.as_of::date directory_date,o.expires expiration_date
     from overlap o join people v using(county,provider_id)""")
    q(
        """create temp table rejected as select * from original semi join disputed
        using(county,provider,city,code,role,cents,service_codes,directory_date,expiration_date)
        where network=? and source_sha=? and state='TX' and year=2027 and disclosure_level='product'
          and basis='negotiated' and billing_class='professional' and setting='outpatient' and modifier='' and snapshot=date '2026-11-16'""",
        [network, sha],
    )
    require(
        not q(
            "select * from disputed anti join rejected using(county,provider,city,code,role,cents,service_codes,directory_date,expiration_date) limit 1"
        ).fetchall(),
        "Missing displayed link",
    )
    summary = {}
    for name, clause in [
        ("prior", ""),
        (
            "revised",
            "anti join disputed using(county,provider,city,code,role,cents,service_codes,directory_date,expiration_date)",
        ),
    ]:
        r = q(
            f"""select count(*) price_links,count(distinct plan_id) plans,count(distinct(plan_id,county)) offerings,count(distinct(plan_id,county,code)) services
          from original {clause} where network=? and source_sha=?""",
            [network, sha],
        )
        summary[name] = dict(zip([c[0] for c in r.description], r.fetchall()[0]))
    print(tag, summary, flush=True)
    return summary


def run(tag):
    db = prepare(tag)
    conflicts(db)
    summary = attach(db, tag)
    with reservation(50000000) as root:
        path = Path(
            tempfile.mkdtemp(
                prefix=f"bcbstx-conflict-{tag}-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        for table in ("overlap", "rejected"):
            db.table(table).write_parquet(
                str(path / f"{table}.parquet"), compression="zstd"
            )
        details = {
            "input": str(BASE),
            "input_hash": PIN,
            "panel_hash": PANELS_SHA[tag],
            "network": PANELS[tag][-2],
            "source_sha": PANELS[tag][-1],
            "measures": summary,
            "scope": "Remove rejected only. Same NPI, EIN, product, unmodified professional outpatient FFS and overlapping role-compatible place of service with multiple positive negotiated rates. Historical product evidence only.",
            "files": {p.name: hashfile(p) for p in path.glob("*.parquet")},
        }
        (path / "manifest.json").write_text(json.dumps(details, indent=2))
    db.close()
    print(path, details["files"], flush=True)
