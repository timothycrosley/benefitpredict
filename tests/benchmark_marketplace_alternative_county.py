"""Intersect distinct evidence opportunities with the original gross county losses."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_alternative_queue import (
    BASE,
    COVERAGE,
    PIN,
    checked,
    hashfile,
    require,
)
from scripts.wa_storage import data_directory, reservation
from tests.benchmark_marketplace_fl066_pos import POS_PIN


def run(d):
    losses = BASE / "filter-review-s3hu3ngr/county-changes.csv"
    require(
        hashfile(losses)
        == "a94108fd7e49ade7c90ff037ba84f5f052f24befb52c29f76485267f78f5e6df",
        "Loss file changed",
    )
    d.read_csv(str(losses), all_varchar=True).create_view("losses")
    path = COVERAGE / "services.parquet"
    require(
        hashfile(path) == checked(COVERAGE / "summary.json", PIN)["services"],
        "Service drift",
    )
    d.read_parquet(str(path)).create_view("alt")
    pos = BASE / "fl066-pos-96wmeco0"
    require(
        hashfile(pos / "positions.parquet")
        == checked(pos / "summary.json", POS_PIN)["sha256"],
        "Florida drift",
    )
    d.read_parquet(str(pos / "positions.parquet")).create_view("positions")
    raw = BASE / "fl066-raw-pos-2ibum8xx"
    proof = checked(
        raw / "summary.json",
        "db3633cd62cc255b38abdd11020f63120adde19cca821607a1cc6a1bca2ad0ab",
    )
    ids = [
        v["witness"]
        for v in checked(raw / "evidence.json", proof["evidence_sha256"])
        if not v["holds"]
    ]
    ga = BASE / "ga-065-raw-io58uxhe"
    ga_meta = checked(
        ga / "summary.json",
        "d484d014176b11c9a49ee05c30e7f1a60d476521d35594237e304c0b55f08204",
    )
    require(hashfile(ga / "passed.parquet") == ga_meta["passed"], "GA drift")
    d.read_parquet(str(ga / "passed.parquet")).create_view("ga")
    d.execute(
        """create table candidates as
        select 'Centene' panel,state,plan_id as plan,county,code,narrow from alt
        where not covered and multi and baseline is not null
        union all select distinct 'Oscar','FL',plan_id,county,code,false from positions
        where clean_place and clean_label and sibling_terms and link_id//100 in (select unnest(?))
        union all select distinct 'Oscar GA','GA',plan_id,county,code,false from ga where dual and exact_sibling""",
        [ids],
    )
    ne = checked(
        BASE / "rushville-plans-u7kp_qi7/supplement.json",
        "ad69846c3088e5e8b93ea90f2094100c2edc6bd2e8797109b2dd13fe95704194",
    )
    d.executemany(
        "insert into candidates values ('Rushville','NE',?,?,?,false)",
        [
            (r["plan"], r["county"], r["code"])
            for r in ne["historical_products"]
            if r["credit"] == 0
        ],
    )
    require(
        d.execute(
            "select count(*),count(distinct(plan,county,code)) from candidates"
        ).fetchone()
        == (65072, 65072),
        "Unexpected overlap",
    )
    d.execute("""create table classified as
      select * from candidates left join losses using(state,plan,county)""")
    require(
        d.execute("select count(*) from classified").fetchone() == (65072,),
        "Multiple initial reasons",
    )

    def stats(groups):
        cur = d.execute(f"""select {groups},count(*) units,count(distinct(plan,county)) listings,count(distinct plan) plans,
            countif(narrow) narrow_options,countif(code='99213') office from classified group by all order by all""")
        return [
            dict(zip([x[0] for x in cur.description], row, strict=True))
            for row in cur.fetchall()
        ]

    return {
        "overlap": stats("panel,reason"),
        "markets": stats("panel,state,reason"),
        "services": stats("panel,code,reason"),
        "scope": "Historical opportunities only. Reason reflects original all-service county change. Null means outside that change list. Narrow applies only to Centene.",
        "verified_gains": 0,
        "source": PIN,
    }


def main():
    with duckdb.connect(
        config={"memory_limit": "300MB", "threads": 1, "max_temp_directory_size": "0GB"}
    ) as d:
        report = run(d)
        print(report["overlap"], flush=True)
        with reservation(8000000):
            out = Path(
                tempfile.mkdtemp(prefix="alternative-county-", dir=data_directory(BASE))
            )
            d.execute(
                "copy (select * from classified order by all) to ? (format parquet,compression zstd)",
                [str(out / "services.parquet")],
            )
            report["sha256"] = hashfile(out / "services.parquet")
            (out / "summary.json").write_text(json.dumps(report, indent=2))
            print(out, hashfile(out / "summary.json"))


if __name__ == "__main__":
    main()
