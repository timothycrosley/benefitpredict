"""Aggregate-only review. No clinical records, provider roster scan, or price credit."""

import json
from pathlib import Path

import duckdb

from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import REPORT

PINS = {
    "GA-premier": (
        "ambetter-ga-premier-qrp5rpgh",
        "922c5de31df3006b1472ae5b487cb8f44d1c22d086c6423bbff3abf92b5fa2ac",
        "937570d94fe5d4bbaa868b2a26d7e5ae09f8956a61c3343cbbe9380e8d6f8292",
        "Exchange GA",
    ),
    "OH": (
        "ambetter-oh-4bo8w_eu",
        "ea84e859b05a95bfe43d14316a1d04ec5ee81a5824c2cfaf8b2f21eacf6684a0",
        "8cef3cafa3f287d822dfa902b378b264933d3483959ff3682a0970e07405e65e",
        "Exchange OH",
    ),
}
HELD = REPORT / "basket-rules-pj17u7w5/held.json"
VA = Path("build/discovery-va-consumer/fees.json")
CODES = {"G0108", "99406"}


def competition(db):
    result = {}
    for k, cols in [("npi", "npi"), ("npi_biller", "npi,org")]:
        n, multi, groups, conflicts, primary = db.execute(f"""
          with counts as (select {cols},count(distinct org) billers,
                count(distinct provider_group_id) groups_seen,
                count(distinct negotiated_rate) amounts,bool_or(role='primary') primary_seen
                from matched group by all)
          select count(*),countif(billers>1),countif(groups_seen>1),countif(amounts>1),
                 countif(primary_seen) from counts""").fetchone()
        result[k] = {
            "observed": n,
            "multi_biller": multi,
            "multi_group": groups,
            "multiple_amounts": conflicts,
            "primary_overlap": primary,
        }
    return result


def screen(db, panel, held):
    folder, first, second, label = PINS[panel]
    path = REPORT / folder
    require(digest(path / "evidence.json") == first, "Panel drift")
    evidence = json.loads((path / "evidence.json").read_bytes())
    src = Path(evidence["source"])
    require(digest(src / "evidence.json") == second, "Rate manifest drift")
    meta = json.loads((src / "evidence.json").read_bytes())
    require(evidence["sha256"] == meta["inputs"]["digest"], "Inconsistent disclosure")
    for name, data, key in [
        ("evidence", path, evidence["files"]),
        ("identity_map", path, evidence["files"]),
        ("rates", src, meta["hashes"]),
        ("rate_providers", src, meta["hashes"]),
    ]:
        p = data / (name + ".parquet")
        require(digest(p) == key[p.name], "Input drift")
        db.read_parquet(str(p)).create_view(name)
    require(
        db.execute(
            "select count(*) from (select county,provider_id from identity_map group by all having count(distinct org)>1)"
        ).fetchone()
        == (0,),
        "Identity ambiguity",
    )
    require(
        db.execute(
            "select count(*) from evidence where code in ('99406','G0108') or not list_contains(network_labels,?) or source_sha<>? or network<>?",
            [label, evidence["sha256"], evidence["network"]],
        ).fetchone()
        == (0,),
        "Scope drift",
    )
    db.execute(
        """create temp table terms as select * from rates where billing_code='G0108'"""
    )
    require(
        db.execute("""select bool_and(billing_code_type='HCPCS' and billing_class='professional' and negotiation_arrangement='ffs'
      and negotiated_type='negotiated' and setting='outpatient' and expiration_date='12/31/9999'
      and negotiated_rate>0 and isfinite(negotiated_rate) and abs(round(negotiated_rate*100)-negotiated_rate*100)<1e-7
      and (modifiers<>'' or service_codes='11' or not list_contains(string_split(service_codes,','),'11') and service_codes not in ('','00','CSTM-00'))) from terms""").fetchone()
        == (True,),
        "Review overlapping terms",
    )
    db.execute("""create temp table matched as
        with sites as (select distinct provider_group_id,npi,org,role,plan_id,county
          from evidence join identity_map using(county,provider_id))
        select s.*,r.negotiated_rate from sites s join rate_providers l using(provider_group_id)
          join terms r using(rate_group_id) where r.modifiers='' and r.service_codes='11'""")
    rows = db.execute("""select count(distinct npi) npi_count,count(distinct org) biller_count,count(distinct county) counties,
         count(distinct plan_id) plans,count(distinct negotiated_rate) amounts,list(distinct role order by role) roles
         from matched group by provider_group_id order by all""")
    keys = [r[0] for r in rows.description]
    groups = [dict(zip(keys, row, strict=True)) for row in rows.fetchall()]
    controls = [r for r in held if r["panel"] == panel and r["code"] in CODES]
    require(
        len(controls) == 2
        and all(
            r["digest"] == evidence["sha256"] and r["network"] == evidence["network"]
            for r in controls
        ),
        "Held review changed",
    )
    return {
        "folder": folder,
        "manifest_hashes": [first, second],
        "source": evidence["url"],
        "controls": controls,
        "g0108_groups": groups,
        "g0108_competition": competition(db),
    }


def review():
    require(
        digest(HELD)
        == "8132a05ce1dda03d0dc88b347a54c59597f18917e63a8ad29e235e3d866fd8cb"
        and digest(VA)
        == "3fc3bec38ec651ca11e6799cb9ab226a8e157d6feebfb01413f5da385ad73ab0",
        "Prior review drift",
    )
    held = json.loads(HELD.read_bytes())["rows"]
    va = json.loads(VA.read_bytes())["scope"]
    out = {
        "sources": {str(p): digest(p) for p in (HELD, VA)},
        "verified": 0,
        "scope": "Held. Roles refer to prior other-service records. Competition covers only groups represented there. No inference of service provision or pricing.",
        "VA": {
            "columns": va["columns"],
            "rows": [r for r in va["rows"] if r[0] in CODES],
        },
    }
    for k in PINS:
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "160MB",
                "max_temp_directory_size": "0GB",
            }
        ) as db:
            out[k] = screen(db, k, held)
    return out


if __name__ == "__main__":
    Path("build/discovery-va-consumer/service-competition.json").write_text(
        json.dumps(review(), sort_keys=True, indent=2) + "\n"
    )
