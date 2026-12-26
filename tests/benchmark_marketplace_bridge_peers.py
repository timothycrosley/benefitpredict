"""Private typed Centene peers by exact anchor and all overlapping billing identities.

Run PYTHONPATH=.:src .venv/bin/python -B tests/benchmark_marketplace_bridge_peers.py
A clear peer test is not evidence of service capability, geography, or current prices.
"""

import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_ky_expand import network_match
from tests.benchmark_marketplace_bridge_roster import PIN, B, h

ROSTER = h.OUT / "bridge-roster-gw8z9pa7"
ROSTER_PIN = "4e04d208f4ea65b29ae6ef6871f51da8d6a07bb870579c35a719f2801e1fe648"
CONFIG = {
    "threads": 1,
    "memory_limit": "270MB",
    "max_temp_directory_size": "0GB",
    "preserve_insertion_order": False,
}


def register(db, path, pin, name):
    h.require(h.hashfile(path) == pin, "Changed " + name)
    db.read_parquet(path).create_view(name)


def screen(db):
    q = db.execute
    # No site selection here. Retain the full bridge key for subsequent joins.
    q("""create temp table targets as select distinct l.plan_id,l.county,l.provider_id,l.org,
        l.provider_group_id,r.npi,l.role,l.code,l.cents,l.network
        from roster r join bridge l using(plan_id,county,provider_id,org,provider_group_id)
        where not l.in_alt""")
    q(
        """create temp table anchors as select distinct npi,org,provider_group_id,code,cents from targets"""
    )
    # Every label, every group, including biller-only and clinician-only competitors.
    q("""create temp table matched as
        with persons as (select npi,provider_group_id,
        case when tin_type='ein' then 't'||replace(tin,'-','') end org from providers)
        select distinct npi,org,provider_group_id from persons
        where npi in (select npi from anchors) or org in (select org from anchors)""")
    q("""create temp table peers as
        select distinct a.*,m.provider_group_id as peer_group, true same_npi,
        coalesce(a.org=m.org,false) as same_org from anchors a join matched m using(npi)
        union
        select distinct a.*,m.provider_group_id as peer_group,coalesce(a.npi=m.npi,false) as same_npi,
        true same_org from anchors a join matched m using(org)""")
    q("""create temp table contracts as
        with parsed as (
        select provider_group_id as peer_group, billing_code as code, rate_group_id, negotiated_rate,
          billing_class,modifiers,setting,negotiation_arrangement,negotiated_type,billing_code_type,
          list_transform(string_split(service_codes,','),lambda x:trim(x)) places,
          coalesce(regexp_full_match(service_codes,' *[0-9]{2} *(, *[0-9]{2} *)*')
                    and not list_contains(places,'00'),false) explicit_pos,
          case when regexp_full_match(expiration_date,'[0-9]{2}/[0-9]{2}/[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2}')
               then try_strptime(expiration_date,['%m/%d/%Y','%Y-%m-%d'])::date end expires
        from rates join rate_providers using(rate_group_id)
        where billing_code in (select code from anchors)
          and billing_class is distinct from 'institutional' and setting is distinct from 'inpatient'
          and not coalesce(regexp_full_match(modifiers,'[A-Z0-9]{2}(,[A-Z0-9]{2})*'),false))
        select *,coalesce(explicit_pos and billing_class='professional' and modifiers=''
                and negotiation_arrangement='ffs' and negotiated_type='negotiated'
                and billing_code_type in ('CPT','HCPCS') and setting in ('outpatient','both')
                and negotiated_rate>0 and isfinite(negotiated_rate)
                and abs(round(negotiated_rate*100)-negotiated_rate*100)<0.000001
                and expires>=date '2027-01-01',false) valid
        from parsed where (not explicit_pos or list_contains(places,'11')) and
        (expires is null or expires>=date '2027-01-01')""")
    q("""create temp table checks as with alternatives as (
        select p.*,c.rate_group_id,valid,on_panel,same_npi and same_org as both_ids,
        valid and abs(negotiated_rate*100-cents)>0.000001 as differs,
        case when valid then round(negotiated_rate*100)::bigint end amount
        from peers p join contracts c using(peer_group,code) left join labels using(peer_group))
        select npi,org,provider_group_id,code,cents,
        bool_or(both_ids and peer_group=provider_group_id and valid and not differs and on_panel) anchor,
        bool_or(not valid or on_panel is null) unresolved,
        bool_or(differs and both_ids) exact_conflict,
        bool_or(differs and same_npi and not same_org) clinician_conflict,
        bool_or(differs and same_org and not same_npi) biller_conflict,
        bool_or(differs and on_panel) panel_conflict,
        bool_or(differs and not on_panel) outside_conflict,
        bool_or(same_npi and not same_org) alternate_biller,
        bool_or(differs) conflict, list(distinct amount order by amount) filter(valid) amounts
        from alternatives group by all""")
    h.require(
        q(
            "select count(*) from anchors anti join (from checks where anchor) using(npi,org,provider_group_id,code,cents)"
        ).fetchone()
        == (0,),
        "Unconfirmed bridge anchor",
    )
    q("""create temp view result as select *,not (unresolved or conflict) as consistent,
           not (unresolved or conflict or alternate_biller) as singleton
        from targets join checks using(npi,org,provider_group_id,code,cents)""")


def summary(db):
    result = {}
    for name, pred in [
        ("all", "true"),
        ("unresolved", "unresolved"),
        ("exact", "exact_conflict"),
        ("npi_only", "clinician_conflict"),
        ("biller_only", "biller_conflict"),
        ("panel", "panel_conflict"),
        ("outside", "outside_conflict"),
        ("conflict", "conflict"),
        ("consistent", "consistent"),
        ("singleton", "singleton"),
    ]:
        result[name] = (
            db.execute(f"""select count(*),count(distinct npi),count(distinct org),
         count(distinct(plan_id,county)),count(distinct(plan_id,county,code)) from result where {pred}""").fetchone()
        )
    return result


def audit(db, key, roster, bridge, panel, out):
    filename = key + ".parquet"
    register(db, ROSTER / filename, roster, "roster")
    if not db.execute("select 1 from roster limit 1").fetchall():
        return
    register(db, B / filename, bridge["sha"], "bridge")
    ref = panel["evidence"]
    src = Path(
        h.checked(Path(ref["folder"]) / "evidence.json", ref["sha256"])["source"]
    )
    projection = h.checked(src / "evidence.json", bridge["projection"])
    h.require(
        src.name
        == projection["inputs"]["digest"]
        == bridge["source"]
        == panel["source"],
        "Source drift",
    )
    for t in ["providers", "rates", "rate_providers"]:
        register(db, src / (t + ".parquet"), projection["hashes"][t + ".parquet"], t)
    labels = h.checked(src / "groups.json", projection["hashes"]["groups.json"])
    label = key.removesuffix("-sites").removesuffix("-dac")
    db.execute("create temp table labels(peer_group bigint,on_panel boolean)")
    db.executemany(
        "insert into labels values (?,?)",
        [(int(g), network_match(label, v)) for g, v in labels.items()],
    )
    screen(db)
    path = out / filename
    db.execute(
        "copy (select ? as panel,* from result order by all) to ? (format parquet,compression zstd)",
        [key, str(path)],
    )
    return {"summary": summary(db), "sha": h.hashfile(path), "source": src.name}


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with h.reservation(75_000_000):
        roster = h.checked(ROSTER / "review.json", ROSTER_PIN)
        bridge = h.checked(B / "review.json", PIN)
        panels = h.checked(h.BASE / "summary.json", h.PIN)
        h.require(roster["parent"] == PIN, "Roster parent")
        out = Path(
            tempfile.mkdtemp(prefix="bridge-peers-", dir=h.data_directory(h.OUT))
        )
        print(out, flush=True)
        reports = {}
        for k, pin in roster["panels"].items():
            with duckdb.connect(config=CONFIG) as db:
                result = audit(db, k, pin, bridge["panels"][k], panels[k], out)
                if result:
                    reports[k] = result
        with duckdb.connect(config=CONFIG) as db:
            db.read_parquet(str(out / "*.parquet")).create_view("result")
            totals = summary(db)
            h.require(
                totals["all"][1] == roster["totals"][1] == 112, "Missing clinicians"
            )
        report = out / "review.json"
        report.write_text(
            json.dumps(
                {
                    "roster": ROSTER_PIN,
                    "bridge": PIN,
                    "panels": reports,
                    "totals": totals,
                    "columns": [
                        "anchor links",
                        "clinicians",
                        "billers",
                        "plan-counties",
                        "plan-county-codes",
                    ],
                    "credit": 0,
                    "limits": "Retained typed POS11 only. Overlapping counts. No site, capability, raw condition, or eligibility inference.",
                },
                indent=2,
            )
        )
        print(h.hashfile(report), totals, flush=True)


if __name__ == "__main__":
    main()
