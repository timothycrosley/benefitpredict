"""Inpatient setting controls for the immutable published plan and price join.

Run python -m tests.benchmark_additive_setting. No subscriber inputs, no lookup
deletions, no estimates of use. Outputs stay on the verified private volume.
"""

import json
import os
import re
import tempfile
from collections import Counter
from pathlib import Path

import duckdb

from benefitpredict._inpatient import INPATIENT
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SRC = ROOT / "staging/national-coverage/additive-qilaekv2"
BASE = "91a4407f5b0c84e202e0a9cfad83e038a4a196cb390eeae03057a459831482df"
DEST = ROOT / "reports/national-coordination/integration"
CFG = {
    "threads": 1,
    "max_temp_directory_size": "0GB",
    "memory_limit": "420MB",
    "preserve_insertion_order": False,
}


def receipt():
    js = (
        Path("site/app/releases.js")
        .read_text()
        .split("const INPATIENT = new Set([")[1]
        .split("]);")[0]
    )
    require(
        set(re.findall("[0-9a-f]{64}", js)) == INPATIENT, "Setting digests disagree"
    )
    f = SRC / "baseline.json"
    require(hashfile(f) == BASE, "Parent changed")
    return json.loads(f.read_bytes())


def checked(base, state, name):
    key = f"library/{state}/{name}.parquet"
    path = SRC / key
    size, digest = base["files"][key]
    require(path.stat().st_size == size and hashfile(path) == digest, key)
    return str(path)


def survey(db, base):
    facts = {}
    for st, stats in sorted(base["counts"].items()):
        if st == "medicaid":
            continue
        file = checked(base, st, "prices")
        if st == "WA":
            require("sources" not in db.read_parquet(file).columns, "WA changed")
            facts[st] = {"rows": stats["prices"], "held": 0, "sets": []}
            continue
        combos = db.execute(
            """select sources,count(*) n from read_parquet(?) group by all""", [file]
        ).fetchall()
        require(sum(n for _, n in combos) == stats["prices"], "Row mismatch " + st)
        sets = [
            {"sources": s, "n": n, "mixed": bool(set(s) - INPATIENT)}
            for s, n in sorted(combos)
            if set(s) & INPATIENT
        ]
        facts[st] = {
            "rows": stats["prices"],
            "held": sum(m["n"] for m in sets),
            "sets": sets,
        }
        if sets:
            print(st, facts[st]["held"], len(sets), flush=True)
    require(len(facts) == 51, "State drift")
    return facts


CENSUS_SHA = "55887a4b0f53056a48c542ff4ac8431dffbb7814e065c7765d26da1ce9b276bf"
CENSUS = DEST / "digest-audit-0kfzjcn5/sources.json"
WEB = "[0-9]{5}|[0-9]{4}[A-Z]|[A-CE-Z][0-9]{4}|MS-DRG-[0-9]{3}"


def market(d, base, st, facts, out):
    q = d.execute
    for name in ["prices", "plans", "providers"]:
        path = checked(base, st, name)
        d.read_parquet(path, file_row_number=True).create_view(name)
    require(len(facts["sets"]) == 1, "Review multiple affected source sets")
    s = facts["sets"][0]
    q(
        "create temp table routes as select distinct network from prices where sources=?",
        [s["sources"]],
    )
    q("""create temp table plan_map as select year,county,network,plan_id,evidence
        from plans semi join routes using(network)""")
    require(
        not q(
            """select 1 from plan_map group by county,year,plan_id having count(*)!=1 limit 1"""
        ).fetchall(),
        "Duplicate plan",
    )
    q(
        """create temp table panel as select file_row_number as idx,network,county,
          code,provider_id,basis,role,modifier,len(cents) as n,sources=? as held
          from prices semi join routes using(network)""",
        [s["sources"]],
    )
    require(
        not q("""select 1 from panel where held is null or network is null or network='' or n<1 or provider_id<0
           or basis is null or role is null or modifier is null or code is null limit 1""").fetchall(),
        "Incomplete selection",
    )
    require(
        not q(
            "select 1 from panel anti join providers using(provider_id,county) limit 1"
        ).fetchall(),
        "Unknown practice",
    )
    require(
        not q(
            "select 1 from providers group by county,provider_id having count(*)>1 limit 1"
        ).fetchall(),
        "Duplicate provider",
    )
    require(
        not q(
            "select 1 from panel anti join plan_map using(network,county) limit 1"
        ).fetchall(),
        "Orphan network",
    )
    # _prices filters provider, network and code. Explicit basis, role and
    # modifier is the finest supported selection. Unspecified is the coarsest.
    rowfile = out / (st + "-rows.parquet")
    q(
        f"""copy (with hits as (
        select idx,network,county,code,n,held,
            count(*) over specific as exact_n,count(*) over simple as simple_n,
            countif(not held) over specific as kept_exact,countif(not held) over simple as kept_simple,
            regexp_full_match(code,'{WEB}') as web,
            regexp_full_match(code,'[A-Z0-9]+') and not regexp_full_match(code,'D[0-9]{{4}}') and n=1 as singleton
        from panel window simple as (partition by network,county,code,provider_id),
            specific as (partition by network,county,code,provider_id,basis,role,modifier))
        select idx,network,county,code,n,held,web,
          singleton and exact_n=1 as py_specific,singleton and simple_n=1 as py_default,
          singleton and not held and kept_exact=1 as next_specific,
          singleton and not held and kept_simple=1 as next_default from hits
        order by idx) to ? (format parquet,compression zstd)""",
        [str(rowfile)],
    )
    d.read_parquet(rowfile).create_view("observed")
    q("""create temp table services as select county,network,code,
        countif(held) as lookup_rows,sum(n) filter(held) as amount_choices,
        countif(web and held) as web_blocked, countif(web and not held) as web_other,
        countif(held and py_specific) as py_blocked,countif(held and py_default) as default_blocked,
        countif(next_specific) as py_other,countif(next_default) as default_other,
        countif(not py_specific and next_specific) as py_new,
        countif(not py_default and next_default) as default_new
        from observed group by all having bool_or(held)""")
    physical = results(q("select " + SUMMARY + " from services"))[0]
    require(physical["lookup_rows"] == facts["held"], "Physical row mismatch")
    mapfile = out / (st + "-plans.parquet")
    q(
        """copy (from plan_map semi join services using(county,network) order by all)
        to ? (format parquet,compression zstd)""",
        [str(mapfile)],
    )
    q(
        """create temp table weights as select year,county,network,count(*) as mult from plan_map group by all"""
    )
    annual = results(
        q(
            "select year,"
            + WEIGHTED
            + " from services join weights using(county,network) group by year order by year"
        )
    )
    for rec in annual:
        k, plans, pairs = q(
            """select count(distinct county),count(distinct plan_id),count(*)
                   from plan_map semi join services using(county,network) where year=?""",
            [rec["year"]],
        ).fetchall()[0]
        rec.update(counties=k, plans=plans, listings=pairs)
    return {
        "physical": physical,
        "published": annual,
        "mixed": s["mixed"],
        "files": {f.name: hashfile(f) for f in (rowfile, mapfile)},
    }


def results(cur):
    fields = [r[0] for r in cur.description]
    return [dict(zip(fields, r, strict=True)) for r in cur.fetchall()]


MEASURES = {
    "keys": "1",
    "lookup_rows": "lookup_rows",
    "amount_choices": "amount_choices",
    "web_blocked_rows": "web_blocked",
    "web_blocked_keys": "(web_blocked>0)::int",
    "web_no_alternate_keys": "(web_blocked>0 and web_other=0)::int",
    "python_blocked_rows": "py_blocked",
    "python_blocked_keys": "(py_blocked>0)::int",
    "python_no_alternate_keys": "(py_blocked>0 and py_other=0)::int",
    "default_blocked_rows": "default_blocked",
    "default_blocked_keys": "(default_blocked>0)::int",
    "default_no_alternate_keys": "(default_blocked>0 and default_other=0)::int",
    "python_new_rows": "py_new",
    "default_new_rows": "default_new",
}
SUMMARY = ",".join(f"sum({expr}) as {field}" for field, expr in MEASURES.items())
WEIGHTED = ",".join(
    f"sum(mult*({expr})) as {field}" for field, expr in MEASURES.items()
)


def build(out, base, facts):
    states = {}
    annual = {}
    physical = Counter()
    for st, f in sorted(facts.items()):
        if not f["held"]:
            continue
        with duckdb.connect(config=CFG) as db:
            states[st] = m = market(db, base, st, f, out)
            physical.update(m["physical"])
            for rec in m["published"]:
                annual.setdefault(rec["year"], Counter()).update(
                    {k: v for k, v in rec.items() if k != "year"}
                )
            print(st, physical["lookup_rows"], flush=True)
    return {
        "baseline": BASE,
        "bundle": base["bundle"],
        "revision": base["revision"],
        "census": facts,
        "total_rows": sum(f["rows"] for f in facts.values()),
        "physical": physical,
        "annual": annual,
        "states": states,
        "scope": [
            "Original immutable 2026 and 2027 published prices. WA lacks sources. Medicaid outside the marketplace.",
            "Physical keys are state/network/county/code. Annual keys count state/year/plan/county/code. Annual rows repeat physical rows per matched offering.",
            "Rows remain queryable. Web blocked means prior unit-apply now disabled for this practice row. No alternate means no eligible other row at same plan/county/code.",
            "Python blocked counts single-amount rows selectable with all filters (basis, role, modifier). Default counts selections with provider and code only. New means disambiguated after filtering.",
            "Private row idx is zero-based file_row_number of library/state/prices.parquet. Filter held then join state plans ledger on county and network. Includes unheld network peers to check alternatives.",
            "Counts measure available controls before ZIP, household and eligibility screening. No evidence of actual selections, successful benefit adjudication or patient cost.",
        ],
    }


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument(
        "--refresh", action="store_true", help="Rebuild census from pinned prices"
    )
    args = p.parse_args()
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(1_000_000_000):
        base = receipt()
        if args.refresh or not CENSUS.exists():
            with duckdb.connect(config=CFG) as db:
                facts = survey(db, base)
        else:
            require(hashfile(CENSUS) == CENSUS_SHA, "Source survey changed")
            facts = json.loads(CENSUS.read_bytes())
        out = Path(
            tempfile.mkdtemp(prefix="additive-setting-", dir=data_directory(DEST))
        )
        print(out, flush=True)
        report = build(out, base, facts)
        f = out / "report.json"
        f.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
        print(f, hashfile(f), report["physical"], report["annual"])
