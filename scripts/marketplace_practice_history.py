"""Build a private historical group lookup with independently restored billing keys."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_practice_disclosures import (
    OUT,
    PIN,
    checked,
    data_directory,
    hashfile,
    require,
    reservation,
)

RAW = OUT / "practice-disclosures-igrx5d4x"
PROOF = "4a9acd4cbb8dd7c4fe34450bd7ff9e3c5c4f3cbbabf03337fb5dee60662c72d3"
IDENTITIES = {
    "centene-bridge-identity-4op2mbuu": "d75573ab71956f1680c0bf4070d3d64a29f634eee28db737c299987359e14887",
    "centene-bridge-remaining-_ctsxz2_": "833562730911f87679506554614c7de8f4a23c2a94f7f70fa1eec192908f693a",
}


def build_panel(d, raw, identity):
    d.read_parquet(str(identity)).create_view("anchor")
    q = d.execute
    q(
        """create table terms as select *,regexp_replace(upper(business),'[^A-Z0-9]','','g') labelname
 from read_json(?,format='newline_delimited',columns={org:'varchar',provider_group_id:'bigint',reference:'int',member:'int',business:'varchar',labels:'varchar[]',on_panel:'boolean',people:'int',code:'varchar',system:'varchar',version:'varchar',arrangement:'varchar',item:'int',rate:'int',price:'int',status:'varchar',cents:'bigint',terms:'json'})""",
        [str(raw)],
    )
    require(
        not q(
            "select 1 from anchor where identity_status is distinct from 'exact' limit 1"
        ).fetchone(),
        "Unresolved identity",
    )

    q("""create table support as
 select distinct a.*,t.system,t.version,t.labels,t.reference,t.member,t.item,t.rate,t.price,t.terms
 from anchor a join terms t using(org,provider_group_id,code,cents)
 where t.on_panel and t.status='unmodified' and t.labelname=regexp_replace(upper(a.provider),'[^A-Z0-9]','','g')""")
    require(
        not q(
            "select * from anchor except select * exclude(system,version,labels,reference,member,item,rate,price,terms) from support limit 1"
        ).fetchone(),
        "Missing source witness",
    )
    q("""create table result as with groups as (
 select org,provider_group_id,code,system,list(distinct cents order by cents) filter(status='unmodified') group_prices
 from terms group by all),
 peers as (select org,code,system,list(distinct cents order by cents) filter(status='unmodified' and on_panel) panel_prices,
 list(distinct cents order by cents) filter(status='unmodified') all_prices,
 countif(status not in ('unmodified','modified','other_setting')) unresolved
 from terms group by all)
 select * from support join groups using(org,provider_group_id,code,system) join peers using(org,code,system)""")
    require(
        q("select count(*) from support").fetchone()
        == q("select count(*) from result").fetchone(),
        "Lost match",
    )
    return q("""select in_alt,count(*),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),
 count(distinct(plan_id,county,code)) filter(len(all_prices)=1 and unresolved=0),
 count(distinct(plan_id,county,code)) filter(len(group_prices)>1),
 count(distinct(plan_id,county,code)) filter(len(panel_prices)>1)
 from result group by all order by all""").fetchall()


def run():
    raw = checked(RAW / "report.json", PROOF)
    reports = {}
    with reservation(150000000):
        dest = Path(tempfile.mkdtemp(prefix="group-history-", dir=data_directory(OUT)))
        print(dest, flush=True)
        for label, pin in IDENTITIES.items():
            parent = checked(OUT / label / "review.json", pin)
            require(parent["bridge"] == PIN, "Identity bridge drift")
            for panel, meta in parent["panels"].items():
                if "skipped" in meta or not meta["rows"]:
                    continue
                src = raw[panel]
                f = RAW / (panel + ".jsonl")
                p = OUT / label / (panel + ".parquet")
                require(
                    hashfile(f) == src["evidence"]
                    and hashfile(p) == meta["sha"]
                    and meta["source"] == src["source"]
                    and panel not in reports,
                    "Wrong panel",
                )
                with duckdb.connect(
                    config={
                        "threads": 1,
                        "memory_limit": "360MB",
                        "max_temp_directory_size": "0B",
                    }
                ) as d:
                    stats = build_panel(d, f, p)
                    pins = {}
                    for table in ("terms", "result"):
                        path = dest / (panel + "-" + table + ".parquet")
                        d.execute(
                            "copy (from "
                            + table
                            + " order by all) to ? (format parquet,compression zstd)",
                            [str(path)],
                        )
                        pins[table] = hashfile(path)
                    reports[panel] = {
                        "source": src["source"],
                        "date": src["header"]["last_updated_on"],
                        "files": pins,
                        "stats": stats,
                    }
        require(reports.keys() == raw.keys(), "Missing panel")
        report = dest / "report.json"
        report.write_text(
            json.dumps(
                {"panels": reports, "parents": IDENTITIES, "raw": PROOF, "credit": 0},
                indent=2,
            )
        )
        print(hashfile(report))


if __name__ == "__main__":
    run()
