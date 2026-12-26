"""Prioritize typed roster reviews. Header samples never qualify a price or route."""

import csv
import gzip
import json
import math
import re
import sys
import tempfile
import time
from compression import zstd
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import nullcontext
from pathlib import Path

import duckdb

from scripts.broad_roster import OUT, inputs
from scripts.marketplace_discovery import DEST, open_db
from scripts.wa_storage import data_directory, reservation


def scan(db):
    folder = Path(tempfile.mkdtemp(prefix="billing-", dir=data_directory(DEST)))
    path = folder / "ranges.parquet"
    db.execute(
        """copy (select split_part(file_name,'/',-2) as sha,sum(num_values) filter(path_in_schema='tin') as roster_rows,
 countif(path_in_schema='tin' and regexp_full_match(stats_min_value,'1[0-9]{9}') and regexp_full_match(stats_max_value,'1[0-9]{9}')) as npi_ranges,
 countif(path_in_schema='business_name' and stats_max_value='') as empty_names
 from parquet_metadata(?) where path_in_schema in ('business_name','tin') group by 1) to ? (compression zstd)""",
        [[str(OUT / h / "providers.parquet") for h, _, _ in inputs()], str(path)],
    )
    print(path, flush=True)
    return path


def sample(path):
    start = time.monotonic()
    try:
        reader = {".gz": gzip.open, ".zst": zstd.open}.get(path.suffix, open)
        with reader(path, "rb") as stream:
            data = stream.read(256 * 1024)
        typed = bool(re.search(rb'"tin"\s*:\s*\{[^{}]*"type"\s*:\s*"npi"', data))
        networks = set()
        for value in re.findall(rb'"network_name"\s*:\s*(\[[^\]]*\])', data):
            names = json.loads(value)
            networks.update(n for n in names if isinstance(n, str) and n.strip())
        status = (
            "multiple networks"
            if len(networks) > 1
            else "review typed roster"
            if typed
            else "no typed NPI in sample"
        )
        return status, typed, json.dumps(sorted(networks)), time.monotonic() - start
    except FileNotFoundError:
        status = "missing file"
    except ValueError, OSError, EOFError, zstd.ZstdError:
        status = "unsupported format"
    return status, False, "[]", time.monotonic() - start


def update(db, rows):
    db.executescript("""
        create table if not exists billing_probe(sha primary key,finding,typed,networks,seconds,at);
        create table if not exists panel_review(sha primary key,state,scope,score,report,proof);
        create table if not exists multipart_review(sha,score,folder,checked_at,primary key(sha,score));
        create temp table hints(sha primary key,roster_rows);
        create temp table processed(sha primary key);
    """)
    db.executemany("insert into hints values(?,?)", rows)
    report = Path(
        db.execute("select version from imported where name='score'").fetchone()[0]
    )
    data = json.loads((report / "report.json").read_bytes())
    db.executemany(
        "insert or ignore into processed values(?)",
        [
            (r["billing"]["source"],)
            for r in (data.get("integrated") or {}).values()
            if r.get("billing")
        ],
    )
    db.commit()
    jobs = db.execute("""select h.sha,path from hints h join asset using(sha)
        left join billing_probe b using(sha) left join opportunity using(sha)
        where b.sha is null order by expected/(1+bytes/100000000.0) desc""").fetchall()
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(sample, Path(path)): sha for sha, path in jobs}
        for i, future in enumerate(as_completed(futures), 1):
            db.execute(
                "insert or ignore into billing_probe values(?,?,?,?,?,datetime('now'))",
                (futures[future], *future.result()),
            )
            if i % 100 == 0:
                db.commit()
    db.commit()
    db.create_function(
        "log1p", 1, lambda x: math.log1p(max(0.0, float(x or 0.0)))
    )
    db.executescript("""drop table if exists billing_review;
        create table billing_review as
        with excluded as (
          select sha from source join hints using(sha) group by sha
          having min(lower(url) glob '*_vsp-vision-care_vsp-choice_in-network-rates.json')=1
        ), unique_plans as (
          select e.sha,plan,max(case e.basis when 'exact' then 1.0 when 'index ID' then 0.8
          when 'network-name match' then 0.4 else 0.15 end) confidence
          from evidence e join hints using(sha) where e.sha not in (select sha from excluded) group by e.sha,plan
        ), attributed as (
          select *,count(*) over(partition by plan) files from unique_plans
        ), gaps as (
          select plan,state,count(*) offerings,sum(weight*(denominator-services)/denominator) gap,
          sum((weight*(denominator-services)/denominator + case when services=0 then 0.001 else 0.0 end)*case when basis='exact' then 1.0
            when network is null then 0.05 else 0.2 end) routed
          from offering group by plan,state
        ), totals as (
          select sha,group_concat(distinct state) markets,count(*) plans,sum(offerings) offerings,
          sum(gap*confidence) expected,sum(routed*confidence/files) allocated from attributed join gaps using(plan) group by sha
        )
        select h.sha,case when h.sha in (select sha from excluded) then 'vision only' when p.sha is not null then 'processed candidate'
          when z.sha is not null then 'exact panel reviewed' when m.sha is not null then 'multipart evidence reviewed' when a.sha is null then 'missing file' when plans is null then 'missing plan link'
          when networks like '%OFF EXCHG%' then 'separate off-exchange review' when instr(markets,',')>0 then 'check cross-state network scope' else finding end action,typed,networks,markets,plans,offerings,round(expected,2) weighted_gap,
          roster_rows,a.bytes,case when h.sha in (select sha from excluded) or p.sha is not null or m.sha is not null or z.sha is not null or networks like '%OFF EXCHG%' then 0 else
          allocated
          *(case when instr(markets,',')>0 then 0.05 else 1.0 end)
          *(case when finding='review typed roster' then 1.0 when typed then 0.2 else 0.05 end)
          *(case when coalesce(roster_rows,0)>=100 then 1.0 when coalesce(roster_rows,0)>=25 then 0.25 else 0.05 end)
          *log1p(coalesce(roster_rows,0))
          /(1.0+log1p(coalesce(a.bytes,0)/100000000.0)) end priority
        from hints h left join asset a using(sha) left join billing_probe using(sha)
        left join totals using(sha) left join processed p using(sha) left join panel_review z on h.sha=z.sha and z.score=(select version from imported where name='score') left join multipart_review m on h.sha=m.sha and m.score=(select version from imported where name='score');""")
    cur = db.execute("select * from billing_review order by priority desc,sha")
    tmp = DEST / "billing-review.tmp"
    with tmp.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([c[0] for c in cur.description])
        writer.writerows(cur)
    tmp.replace(DEST / "billing-review.csv")
    print(
        "New probes",
        len(jobs),
        db.execute(
            "select action,count(*),sum(typed) from billing_review group by action"
        ).fetchall(),
    )


def run(path=None, inventory=None):
    with (
        reservation(1_000_000_000) if inventory is None else nullcontext(),
        duckdb.connect(
            config={
                "threads": 5,
                "memory_limit": "4GB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        path = path or scan(d)
        rows = d.execute(
            "select sha,roster_rows from read_parquet(?) where npi_ranges>0 and empty_names>0",
            [str(path)],
        ).fetchall()
        db = inventory or open_db(DEST / "inventory.sqlite")
        try:
            update(db, rows)
        finally:
            if inventory is None:
                db.close()


if __name__ == "__main__":
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
