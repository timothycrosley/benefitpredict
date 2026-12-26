"""Measure historical alternatives against a frozen reviewed service population."""

import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import duckdb

from scripts.marketplace_alternative_index import (
    CHECKPOINT,
    CONFIG,
    OUT,
    checked,
    data_directory,
    hashfile,
    require,
    reservation,
)
from scripts.marketplace_benchmark_check import snapshot
from scripts.marketplace_service_index import load

INDEX = OUT / "alternative-index-t8e_m_1h"
PIN = "13935285fabbc3ad33bcfa8e907e212c26a4c5aa1c46c4aaafd9bab638dd8d92"
PROGRESS = "5e467eb2e5943585af9a3e9f5ed8c0332e3c8e558604297dfd027275dc898e28"


def compare(d, db, networks):
    marks = ",".join("?" * len(networks))
    keys = "state county plan_id network"
    load(
        d,
        "area",
        keys + " total inferred prior",
        db.execute(
            f"""select state,county,plan,network,current_services,inferred_product,services
      from current_basket where network in ({marks})""",
            networks,
        ).fetchall(),
    )
    for name, table in [
        ("base", "product_unit"),
        ("screened", "reviewed_product_unit"),
        ("pos_gain", "observation_review"),
    ]:
        load(
            d,
            name,
            keys + " code",
            db.execute(
                f"select state,county,plan,network,code from {table} where network in ({marks})",
                networks,
            ).fetchall(),
        )
    q = d.execute
    require(
        not q("""select 1 from area left join (select state,county,plan_id,network,count(distinct code) n from base group by all)
       using(state,county,plan_id,network) where total::int is distinct from coalesce(n,0) or total is distinct from inferred or prior::int is distinct from 0 limit 1""").fetchone(),
        "Unaccounted baseline prices",
    )
    q("""create or replace temp table services as
        with candidates as (
         select state,county,plan_id,network,code,
         bool_or(review!='expanded or new plan' and status='multiple observed amounts') multi,
         bool_or(review!='expanded or new plan' and status='billing identity only') uncertain_identity,
         bool_or(review!='expanded or new plan' and status='multiple observed amounts' and
             list_max(raw_cents)*10<=list_min(raw_cents)*11) narrow
         from a where role_place and snapshot is not null and unknown=0 and status in ('multiple observed amounts','billing identity only')
         group by all),
        existing as (select * from screened union select * from pos_gain)
        select c.*,total::int baseline, e.code is not null covered,b.code is not null original
        from candidates c left join area using(state,county,plan_id,network)
        left join existing e using(state,county,plan_id,network,code)
        left join (select distinct * from base) b using(state,county,plan_id,network,code)""")
    require(
        not q(
            "select 1 from services group by plan_id,county,code having count(*)>1 limit 1"
        ).fetchone(),
        "Duplicate service",
    )
    return {
        label: q(f"""select count(*),count(distinct(plan_id,county)),count(distinct plan_id),count(distinct(plan_id,county)) filter(where baseline=0)
          from services where {condition}""").fetchone()
        for label, condition in {
            "all": "true",
            "outside": "baseline is null",
            "unreviewed": "not multi and not uncertain_identity",
            "previously_covered": "covered",
            "missing": "not covered and baseline is not null",
            "missing_multiple": "not covered and baseline is not null and multi",
            "missing_narrow_option": "not covered and baseline is not null and narrow",
            "missing_identity_only": "not covered and baseline is not null and uncertain_identity and not multi",
            "missing_multiple_original": "not original and baseline is not null and multi",
        }.items()
    }


def main():
    meta = checked(INDEX / "report.json", PIN)
    require(hashfile(CHECKPOINT / "progress.json") == PROGRESS, "Checkpoint changed")
    ref = snapshot(CHECKPOINT)
    with (
        reservation(60000000),
        closing(sqlite3.connect(ref[0], uri=True)) as db,
        duckdb.connect(config=CONFIG) as d,
    ):
        paths = []
        for k, m in meta.items():
            p = INDEX / (k + ".parquet")
            require(hashfile(p) == m["sha"], "Evidence changed")
            paths.append(str(p))
        d.read_parquet(paths).create_view("a")
        stats = compare(d, db, sorted({m["network"] for m in meta.values()}))
        require(ref == snapshot(CHECKPOINT), "Inventory changed")
        out = Path(
            tempfile.mkdtemp(prefix="alternative-coverage-", dir=data_directory(OUT))
        )
        path = out / "services.parquet"
        d.execute(
            "copy (select * from services order by all) to ? (format parquet,compression zstd)",
            [str(path)],
        )
        report = {
            "index": PIN,
            "checkpoint": PROGRESS,
            "services": hashfile(path),
            "counts": stats,
            "columns": ["units", "listings", "plans", "baseline_empty_listings"],
            "scope": "Exploratory historical product alternatives only. Narrow means at least one scoped max/min <= 1.10, not predictive error.",
        }
        (out / "summary.json").write_text(json.dumps(report, indent=2))
        print(out, stats, hashfile(out / "summary.json"))


if __name__ == "__main__":
    main()
