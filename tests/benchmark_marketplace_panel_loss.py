"""Audit frozen panel losses by link, distinct service and distinct offering. Zero price admission."""

import json
import tempfile
from collections import Counter
from pathlib import Path

import duckdb

from scripts.marketplace_floridablue_overlap import audit
from scripts.marketplace_floridablue_rates import PANELS
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BASE = ROOT / "staging/national-coverage"
REPORTS = ROOT / "reports/national-discovery"
STEPS = ["jp4qqtba", "3r17ayzc", "2wwlxkg4", "dbehz9oj", "zwptuwcg"]
STAGES = [
    "baseline",
    "Ambetter and WellCare",
    "BCBSTX and Oscar",
    "Wellpoint fee",
    "Oscar residual",
]
LATEST = "1bc148317a812c8abc0d7896eaf41841260de1a5d7667152861900d936721c69"
RECHECK = {
    "TX": ("ambetter-tx-recheck-iyo95sqs", "5862a5665da239ecc750"),
    "KY": ("ambetter-ky-recheck-hog5cxlv", "72001:KYN001:2027"),
}
METRICS = [
    "links",
    "distinct_plan_county_code",
    "distinct_plan_county",
    "distinct_plans",
]


def read(d, sql):
    cur = d.execute(sql)
    return [
        dict(zip([x[0] for x in cur.description], row, strict=True))
        for row in cur.fetchall()
    ]


def flow(d, path, expected):
    d.read_parquet(path).create_view("src", replace=True)
    d.execute("""create or replace temp table units as select network,disclosure_level,billing_class,basis,
            plan_id,county,code,count(*) n from src group by all""")
    metrics = """sum(n)::bigint links,count(distinct(plan_id,county,code)) distinct_plan_county_code,
             count(distinct(plan_id,county)) distinct_plan_county,count(distinct plan_id) distinct_plans"""
    actual = read(
        d,
        "select disclosure_level,billing_class,basis,"
        + metrics
        + " from units group by all",
    )
    require(
        sorted(tuple(r.values()) for r in actual)
        == sorted(
            tuple(
                r[k]
                for k in [
                    "disclosure_level",
                    "billing_class",
                    "basis",
                    "price_links",
                    "services",
                    "offerings",
                    "plans",
                ]
            )
            for r in expected
        ),
        "Manifest mismatch",
    )
    return read(d, "select " + metrics + " from units")[0], read(
        d,
        "select network,disclosure_level,billing_class,basis,"
        + metrics
        + " from units group by all order by all",
    )


def diff(a, b):
    return {k: a[k] - b[k] for k in METRICS}


def key(row):
    return tuple(
        row[f] for f in ("network", "disclosure_level", "billing_class", "basis")
    )


def places(d, state, info, path):
    from scripts.broad_roster import wa
    from scripts.marketplace_ambetter_ranges_tx import KY_META, KY_PIN, META, PIN

    folder, pin = (KY_META, KY_PIN) if state == "KY" else (META, PIN)
    audit_pin = {
        "KY": "0715b8fb52820592c687ffaad889013da5529d84b4f5c9268f452e9dfb3ea13b",
        "TX": "5ecf19cc4dc55a322ba41e9588250e525a3b4a3ca497346967953e0407e801c9",
    }[state]
    require(
        hashfile(path / "audit.json") == audit_pin
        and hashfile(folder / "evidence.json") == pin,
        "Review drift",
    )
    expected = json.loads((folder / "evidence.json").read_bytes())["files"]
    for table, f, sha in [
        ("evidence", folder / "evidence.parquet", expected["evidence.parquet"]),
        ("cases", path / "cases.parquet", info["artifacts"]["cases.parquet"]),
    ]:
        require(hashfile(f) == sha, "Cases drift")
        d.read_parquet(f).create_view(table, replace=True)
    d.execute(
        "create or replace temp table allowed(code varchar,role varchar,pos varchar)"
    )
    d.executemany(
        "insert into allowed values (?,?,?)",
        [
            (c, r, pos)
            for c, r in d.execute("select distinct code,role from cases").fetchall()
            for role, m, positions in wa.rules("CPT", c)
            if not m and r == role
            for pos in positions
        ],
    )
    d.execute("""create or replace temp table per_pos as with x as (select distinct npi,county,provider_id,role,code,cents,provider_group_id,rate_group_id,unnest(string_split(service_codes,',')) pos from evidence)
    select p.*,count(distinct c.cents) filter(list_contains(string_split(c.places,','),p.pos)) cnt,
    countif(c.cents=p.cents and list_contains(string_split(c.places,','),p.pos)) corroborations
    from x p semi join allowed using(code,role,pos) join cases c on p.npi=c.npi and p.county=c.county and p.provider_id=c.provider_id and p.role=c.role and p.code=c.code and p.cents=c.prior_cents and p.provider_group_id=c.prior_gid and p.rate_group_id=c.prior_rate_group where origin='prior' group by all""")
    d.execute(
        """create or replace temp table conflicts as select * exclude(pos,cnt,corroborations),count(*) npos,min(cnt) minc,max(cnt) maxc from per_pos group by all"""
    )
    require(
        d.execute("select min(corroborations) from per_pos").fetchall()[0][0] > 0
        and d.execute("select count(*) from conflicts").fetchall()[0][0]
        == d.execute(
            """select count(distinct(npi,county,provider_id,role,code,prior_cents,prior_gid,prior_rate_group)) from cases where origin='prior'"""
        ).fetchall()[0][0],
        "Missing case",
    )
    return {
        "scope": "Disputed same-bill witnesses only. Role-compatible POS per WA rules. Count distinct positive cents in the independently filtered historical case set. A single remaining amount requires broader overlap and site evidence before reuse.",
        "witnesses": read(
            d,
            "select npos,minc,maxc,count(*) witnesses from conflicts group by all order by all",
        ),
        "review": read(
            d,
            "select county,code,role,pos,count(*) witnesses from per_pos where cnt=1 group by all order by all",
        ),
    }


def flags(d, state, old, new):
    folder, net = RECHECK[state]
    path = BASE / folder
    info = json.loads((path / "audit.json").read_bytes())
    display = path / "display.parquet"
    require(
        hashfile(display) == info["artifacts"][display.name]
        and info["before"] == hashfile(old),
        "Display drift",
    )
    d.read_parquet(display).create_view("display", replace=True)
    d.read_parquet(old).create_view("oldrows", replace=True)
    d.read_parquet(new).create_view("newrows", replace=True)
    cols = "county,code,provider,city,role,cents,service_codes"
    d.execute(
        f"""create or replace temp table review as
      select o.plan_id,o.{cols.replace(",", ",o.")},d.conflict,d.ambiguous_price,d.bills>1 multi_bill,d.clinician_conflict,d.multiple_terms,
       contains(o.service_codes,',') multi_pos,n.plan_id is null lost
       from oldrows o join display d using({cols})
       left join newrows n using(network,plan_id,{cols})
       where o.network=?""",
        [net],
    )
    prior = info["prior"][0]["price_links"]
    require(
        d.execute(
            "select count(*),countif(not lost and (conflict or ambiguous_price or multi_bill)),countif(not (conflict or ambiguous_price or multi_bill)) from review"
        ).fetchall()[0]
        == (prior, 0, info["retained"][0]["price_links"]),
        "Decision mismatch",
    )
    return {
        "display_sha": hashfile(display),
        "per_pos": places(d, state, info, path),
        "cells": read(
            d,
            """select conflict,ambiguous_price,multi_bill,clinician_conflict,multiple_terms,multi_pos,lost,count(*) links
        from review group by all order by all""",
        ),
        "waterfall": read(
            d,
            """select case when conflict then 'same bill rate conflict' when ambiguous_price then 'display prices' when multi_bill then 'display bills'
        when lost then 'additional panel screen' else 'retained' end stage,count(*) links,countif(multi_pos) multi_pos_links
        from review group by all order by all""",
        ),
        "combinations": read(
            d,
            """select conflict,ambiguous_price,multi_bill,lost,count(*) links
        from review group by all order by all""",
        ),
    }


def replay(d):
    folders = [BASE / ("participation-" + k) for k in STEPS]
    manifests = [json.loads((p / "manifest.json").read_bytes()) for p in folders]
    m = manifests[-1]
    pins = [hashfile(p / "manifest.json") for p in folders]
    require(
        pins
        == [
            m["parent_sha"],
            m["screened_parent"],
            m["fee_parent"],
            m["oscar_residual"]["parent"],
            LATEST,
        ],
        "Manifest chain",
    )
    steps = [
        {
            "id": k,
            "stage": stage,
            "sha": pin,
            "totals": Counter(),
            "states": {},
            "panel_losses": [],
        }
        for k, stage, pin in zip(STEPS, STAGES, pins, strict=True)
    ]
    controls = {}
    decisions = {}
    summaries = {}
    network_names = {v["network"]: k for k, v in manifests[1]["overlap_review"].items()}
    for state in sorted(m["states"]):
        last = {}
        for i, (item, p, meta) in enumerate(
            zip(steps, folders, manifests, strict=True)
        ):
            ref = meta["states"][state]
            path = p / state / "participation.parquet"
            pin = hashfile(path)
            require(pin == ref["sha256"], "Changed package")
            if pin not in summaries:
                summaries[pin] = flow(d, path, ref["stats"])
            counts, panels = summaries[pin]
            item["totals"].update(counts)
            item["states"][state] = counts
            current = {key(x): x for x in panels}
            if i:
                require(
                    current.keys() == last.keys(),
                    "Unexpected panel removal or insertion",
                )
                for panel, x in current.items():
                    delta = diff(last[panel], x)
                    require(min(delta.values()) >= 0, "Panel expansion")
                    if delta["links"]:
                        item["panel_losses"].append(
                            {
                                "state": state,
                                "label": network_names.get(panel[0]),
                                "panel": panel,
                                "before": last[panel]["links"],
                                **delta,
                            }
                        )
            last = current
            if state == "FL":
                controls[item["id"]] = {
                    tag: [r for r in panels if r["network"] == values[3]]
                    for tag, values in PANELS.items()
                }
        if state in RECHECK:
            decisions[state] = flags(
                d, state, folders[0] / state / path.name, folders[1] / state / path.name
            )
    for i in range(1, len(steps)):
        active = steps[i]
        active["net_loss"] = diff(steps[i - 1]["totals"], active["totals"])
        require(
            sum(x["links"] for x in active["panel_losses"])
            == active["net_loss"]["links"],
            "Count mismatch",
        )
        active["panel_losses"].sort(
            key=lambda x: (
                -x["distinct_plan_county"],
                -x["distinct_plan_county_code"],
                -x["links"],
            )
        )
        if i == 1:
            continue
        blocks = m["fee_blocks"] if i == 3 else m["rejections"]
        counts = Counter()
        for state, files in blocks.items():
            for name, pin in files:
                if i != 3 and name.startswith("oscar-residual") != (i == 4):
                    continue
                f = REPORTS / name
                require(hashfile(f) == pin, "Changed rejection")
                d.read_parquet(f).create_view("rejects", replace=True)
                for row in read(
                    d,
                    "select network,disclosure_level,billing_class,basis,count(*) n from rejects group by all",
                ):
                    counts[(state, *key(row))] += row["n"]
                    r = next(
                        x
                        for x in active["panel_losses"]
                        if x["state"] == state and x["panel"] == key(row)
                    )
                    r["label"] = name
        require(
            counts
            == {(x["state"], *x["panel"]): x["links"] for x in active["panel_losses"]},
            "Block reconciliation",
        )
    require(
        all(v == controls[STEPS[0]] for v in controls.values())
        and all(controls[STEPS[0]].values()),
        "Florida Blue changes",
    )
    return {
        "stages": steps,
        "net_loss": diff(steps[0]["totals"], steps[-1]["totals"]),
        "florida_blue_constant": controls[STEPS[0]],
        "independent": decisions,
        "scope": "Frozen participating price links. Distinct plan county code and listing totals collapse networks, basis and classes. Net changes, not national pricing losses. Panel counts overlap across scopes. Only provider display screens in KY and TX have link-grain combinations here. Disputes cannot establish which price is invalid. No recovered or confirmed-invalid prices claimed. Additional panel screen only counts incremental removals after independent veto. Consult separate POS replay before any recovery.",
    }


def main():
    with reservation(2_000_000):
        with duckdb.connect(
            config={
                "threads": 1,
                "max_temp_directory_size": "0GB",
                "memory_limit": "540MB",
                "preserve_insertion_order": False,
            }
        ) as d:
            report = replay(d)
        print(report["net_loss"], flush=True)
        report["florida_blue_witness_audit"] = audit()
        out = Path(
            tempfile.mkdtemp(
                prefix="panel-loss-",
                dir=data_directory(ROOT / "reports/national-coordination/integration"),
            )
        )
        path = out / "waterfall.json"
        path.write_text(json.dumps(report, indent=2) + "\n")
        print(path, hashfile(path))


if __name__ == "__main__":
    main()
