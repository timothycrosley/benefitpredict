"""Assemble broader prices without changing a single existing plan, price or provider ID."""

import argparse
import json
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from scripts.broad_roster import RESULTS, code_rules, inputs
from scripts.national_breadth import STAGE, baseline, previous
from scripts.national_catalog import encode
from scripts.national_prices import CODES
from scripts.national_release import (
    KAISER_NC,
    KAISER_SC,
    SOUTH_CA,
    existing_practices,
    hashfile,
    practice_labels,
)
from scripts.national_verify import require
from scripts.wa_scan import BILLING, Scan
from scripts.wa_storage import data_directory, reservation

ORDER = "code,network,county,provider_id,basis,role,modifier"


def scanner():
    return Scan(
        set(json.loads(Path("build/hf-wa/deny.json").read_bytes())) - {"gold", "lab"}
    )


def load_sources(db, state, counts, scan):
    q = db.execute
    existing_practices(db, state, scan)
    old = previous(state)
    require(
        q(
            """select count(*) from ((select * exclude(org) from providers except all from read_parquet(?))
              union all (from read_parquet(?) except all select * exclude(org) from providers))""",
            [str(old / "providers.parquet")] * 2,
        ).fetchone()
        == (0,),
        state + " baseline provider drift",
    )
    for table in ["raw", "names", "local_rates", "screened"]:
        q("drop table " + table)
    files = {
        r[0]
        for r in q(
            "select distinct digest from files join plans using(network)"
        ).fetchall()
    }
    require(files == set(counts), "missing eligible source")
    active = sorted(h for h, n in counts.items() if n)
    if not active:
        return False
    return load_units(db, state, counts, scan, [RESULTS / h for h in active])


def load_units(db, state, counts, scan, dirs, *, prepare_labels=None):
    """Use the same source-local roster and billing checks for private candidates."""
    q = db.execute
    active = [d.name for d in dirs]
    require(
        len(active) == len(set(active))
        and set(active) == {h for h, n in counts.items() if n},
        "incomplete screening inputs",
    )
    q(
        """create temp table raw as select id,county,org,practice,city,size,split_part(filename,'/',-2) digest
        from read_json(?,filename=true,format='newline_delimited',columns={id:'INTEGER',county:'VARCHAR',
           org:'VARCHAR',practice:'VARCHAR',city:'VARCHAR',size:'INTEGER'})
        semi join (select distinct county from plans) using(county)""",
        [[str(d / "providers.jsonl") for d in dirs]],
    )
    if state == "CA":
        q(
            """delete from raw where (digest=? and county not in (from unnest(?))) or
             (digest=? and county in (from unnest(?)))""",
            [KAISER_SC, SOUTH_CA, KAISER_NC, [*SOUTH_CA, "06107"]],
        )
    if prepare_labels is not None:
        prepare_labels(db)
    practice_labels(db, scan)
    # Keep string identifiers in small dimensions. A file may map to multiple
    # approved networks. Never join two files' internal provider numbers.
    q("""create temp table src as select row_number() over(order by digest)::int sid,digest
         from (select distinct digest from files)""")
    q("""create temp table network_names as select row_number() over(order by network)::int nid,network
         from (select distinct network from files)""")
    q("""create temp table labels as select row_number() over(order by county,org)::int oid,county,org,
        mode(provider order by provider) provider,mode(city order by city) city
        from raw join names using(practice)
        where regexp_matches(city,'[A-Za-z]') and not regexp_matches(city,'[0-9@]') group by county,org""")
    q("""create temp table mapping as
        select sid,id,oid,nid,size,snapshot,scope='provider scope unverified' as uncertain
        from raw join names using(practice) join (select county,org,oid from labels) using(county,org)
        join src using(digest) join files using(digest) join network_names using(network)
        semi join plans using(network,county)
        where regexp_matches(city,'[A-Za-z]') and not regexp_matches(city,'[0-9@]')""")
    require(
        q(
            "select 1 from mapping group by sid,id,nid having count(*)>1 limit 1"
        ).fetchone()
        is None,
        "ambiguous mapping",
    )
    q(
        """create temp table units as
        select sid,id,code,role,coalesce(modifier,'') as modifier,basis,cents from
        (select *,split_part(filename,'/',-2) digest from read_csv(?,filename=true,
        auto_detect=false,header=false,delim='\t',quote='',escape='',columns={
        'id':'INTEGER','code':'VARCHAR','role':'VARCHAR','modifier':'VARCHAR','basis':'VARCHAR','cents':'BIGINT'}))
        join src using(digest)""",
        [[str(d / "rates.tsv.gz") for d in dirs]],
    )
    observed = dict(
        q(
            "select digest,count(*) from units join src using(sid) group by digest"
        ).fetchall()
    )
    require(observed == {h: counts[h] for h in active}, "incomplete rates")
    for code, role, modifier in q(
        "select distinct code,role,modifier from units"
    ).fetchall():
        require(
            BILLING.fullmatch(code)
            and code not in CODES
            and any((a, b) == (role, modifier) for a, b, _ in code_rules(code)),
            "unexpected billing role " + code,
        )
    q("update units set role='speech-care' where role='speech'")
    require(
        not q("""select 1 from units where cents is null or cents not between 20 and 1000000000
          or basis not in ('fee schedule','negotiated','derived') limit 1""").fetchone(),
        "rate bounds",
    )
    return True


def snapshots(db, work):
    q = db.execute
    # Key all windows by code. Distinct sources with the same date retain
    # their individual amounts and provenance.
    window = """select sid,nid,oid,code,role,modifier,basis,cents,size,snapshot,uncertain
        from units join mapping using(sid,id)
        {restriction}
        qualify snapshot=max(snapshot) over(partition by nid,oid,code,role,modifier,basis)"""
    if work is None:
        q("create temp table candidates as " + window.format(restriction=""))
        q("drop table units")
        return
    # Restrict large windows to complete ranges of codes. Compute the
    # practice-size peak only after all the ranges are available.
    q("create temp table ordered_units as from units order by code")
    q("drop table units")
    q("alter table ordered_units rename to units")
    ranges = q("""with sizes as (select code,count(*) n from units group by code)
        select min(code),max(code) from (select code,sum(n) over(order by code)//10000000 k from sizes)
        group by k order by k""").fetchall()
    for i, (lo, hi) in enumerate(ranges):
        path = work / f"window-{i}.parquet"
        q(
            "copy ("
            + window.format(restriction="where code between ? and ?")
            + ") to ? (format parquet, compression zstd)",
            [lo, hi, str(path)],
        )
    q("drop table units")
    q(f"create temp view candidates as from read_parquet('{work}/window-*.parquet')")


def screen(db, work=None):
    q = db.execute
    snapshots(db, work)
    q(
        """create temp table sizes as select oid,max(size) peak from candidates group by oid"""
    )
    q("""create temp table midpoints as select code,role,modifier,basis,median(cents) midpoint
          from candidates join sizes using(oid)
          where peak<20 or size*10>=peak group by all""")
    q(
        """create temp table kept as
         select code,nid,oid,basis,role,modifier,cents,snapshot,uncertain,sid
         from candidates join sizes using(oid) join midpoints using(code,role,modifier,basis)
         where (peak<20 or size*10>=peak) and cents between midpoint/5 and midpoint*3"""
        + (" order by code" if work is not None else "")
    )
    q("drop view candidates" if work is not None else "drop table candidates")
    q("""create temp table additional as
        select oid,county,provider_id from labels join providers using(county,org)
        union all
        select oid,county,(coalesce(n,0)+row_number() over(partition by county order by org)-1)::int
        from labels semi join kept using(oid) anti join providers using(county,org)
        left join (select county,count(*) n from providers group by county) using(county)""")
    q("""create temp table directory as select * exclude(org) from providers
        union all select county,provider_id,provider,city from labels join additional using(oid,county)
        anti join providers using(county,provider_id)""")
    q("""create temp view joined as
        select code,network,county,provider_id,basis,role,modifier,cents,snapshot,uncertain,digest
        from kept join additional using(oid) join network_names using(nid) join src using(sid)""")


def write_prices(db, folder, old, extra):
    q = db.execute
    core = str(old / "prices.parquet")
    target = folder / "prices.parquet"
    if not extra or q("select 1 from kept limit 1").fetchone() is None:
        shutil.copyfile(core, target)
        return
    # Keep list aggregation memory bounded, even when tens of millions of
    # practice rates share the same national insurer disclosure.
    hist = q(
        """select code,sum(n) from (select code,count(*) n from kept group by code
      union all select code,count(*) from read_parquet(?) group by code) group by code order by code""",
        [core],
    ).fetchall()
    q("create temp table expected_rows(n bigint)")
    chunks = []
    lo = hist[0][0]
    size = 0
    for i, (code, n) in enumerate(hist):
        size += n
        if size < 1_500_000 and i + 1 < len(hist):
            continue
        f = folder / f"part-{i}.parquet"
        q(
            """insert into expected_rows select count(*) from
           (select 1 from kept where code between ? and ? group by code,nid,oid,role,modifier,basis,snapshot)""",
            [lo, code],
        )
        q(
            f"""copy (select * from (
            select * from read_parquet(?) where code between ? and ?
            union all
            select code,network,county,provider_id,basis,role,modifier,
             list(distinct cents order by cents) cents,snapshot,
             if(bool_or(uncertain),'provider scope unverified','single network') as scope,
             list(distinct digest order by digest) sources
            from joined where code between ? and ? group by all
            ) order by {ORDER}) to ? (format parquet,compression zstd)""",
            [core, lo, code, lo, code, str(f)],
        )
        chunks.append(str(f))
        size = 0
        if i + 1 < len(hist):
            lo = hist[i + 1][0]
    if len(chunks) == 1:
        Path(chunks[0]).rename(target)
    else:
        q("set threads=1")
        q(
            "copy (from read_parquet(?)) to ? (format parquet, compression zstd)",
            [chunks, str(target)],
        )
        q("set threads=6")
        for f in chunks:
            Path(f).unlink()


def validate(db, state, folder, old, counts, scan):
    q = db.execute
    for table in ["prices", "plans", "providers"]:
        path = folder / (table + ".parquet")
        check = q(
            "select bool_and(compression='ZSTD'),bool_or(contains(encodings,'DICTIONARY')) from parquet_metadata(?)",
            [str(path)],
        ).fetchone()
        if check == (True, False):
            # DuckDB can skip the dictionary for tiny tables such as Vermont.
            # Reuse the reviewed small-table repair before sealing the candidate.
            from scripts.december_release.reencode import REENCODE

            require(
                q("select count(*) from read_parquet(?)", [str(path)]).fetchone()[0]
                < 5000,
                "unexpected large plain table",
            )
            with TemporaryDirectory(dir=folder.parent) as temp:
                subprocess.run(
                    [
                        "uv",
                        "run",
                        "--offline",
                        "--no-project",
                        "--python",
                        "3.12",
                        "--with",
                        "pyarrow",
                        "python",
                        "-B",
                        "-c",
                        REENCODE,
                        str(folder),
                        temp,
                    ],
                    check=True,
                )
                (Path(temp) / path.name).replace(path)
            check = q(
                "select bool_and(compression='ZSTD'),bool_or(contains(encodings,'DICTIONARY')) from parquet_metadata(?)",
                [str(path)],
            ).fetchone()
        require(check == (True, True), "storage encoding " + table)
        q(f"create temp view output_{table} as select * from '{path}'")
        require(
            q(
                f"select count(*) from (from read_parquet(?) except all from output_{table} "
                + ("where code in (from unnest(?))" if table == "prices" else "")
                + ")",
                [str(old / path.name)] + ([CODES] if table == "prices" else []),
            ).fetchone()
            == (0,),
            table + " baseline loss",
        )
    require(
        q(
            "select 1 from output_providers group by county,provider_id having count(*)!=1 limit 1"
        ).fetchone()
        is None,
        "duplicate provider",
    )
    for city, provider in q(
        "select distinct city,provider from output_providers"
    ).fetchall():
        scan.string(city)
        scan.string(provider)
        require(
            not re.search(
                r"[0-9]{3}[^a-zA-Z]*[0-9]{2}[^a-zA-Z]*[0-9]{4}|@|https?://|\bD[0-9]{4}\b",
                provider,
                re.IGNORECASE,
            ),
            "identifier in provider label",
        )
    for role, basis, modifier, scope in q(
        "select distinct role,basis,modifier,scope from output_prices"
    ).fetchall():
        for value in (role, basis, modifier, scope):
            scan.string(value)
    for table, keys in [
        ("providers", "county,provider_id"),
        ("plans", "county,network"),
    ]:
        require(
            q(
                f"select 1 from output_prices anti join output_{table} using({keys}) limit 1"
            ).fetchone()
            is None,
            "missing " + table,
        )
    require(
        q("""select 1 from (select network,snapshot,unnest(sources) digest from output_prices)
             anti join files using(network,snapshot,digest) limit 1""").fetchone()
        is None,
        "unmatched source",
    )
    require(
        q("""select 1 from output_prices where len(cents)=0 or list_min(cents)<20 or len(sources)=0
         or basis not in ('negotiated','fee schedule','derived')
         or scope not in ('single network','provider scope unverified') limit 1""").fetchone()
        is None,
        "price fields",
    )
    if state == "CA":
        require(
            q(
                """select 1 from output_prices where
            (list_contains(sources,?) and county not in (from unnest(?))) or
            (list_contains(sources,?) and county in (from unnest(?))) limit 1""",
                [KAISER_SC, SOUTH_CA, KAISER_NC, [*SOUTH_CA, "06107"]],
            ).fetchone()
            is None,
            "Kaiser region",
        )
    if counts and any(counts.values()) and q("select 1 from kept limit 1").fetchone():
        expected = q("select sum(n) from expected_rows").fetchone()
        require(
            expected
            == q(
                "select count(*) from output_prices where code not in (from unnest(?))",
                [CODES],
            ).fetchone(),
            "new row count",
        )
    stats = {
        table: q(f"select count(*) from output_{table}").fetchone()[0]
        for table in ["plans", "prices", "providers"]
    }
    stats["codes"], stats["counties"] = q(
        "select count(distinct code),count(distinct county) from output_prices"
    ).fetchone()
    stats["priced_plans"] = q(
        "select count(distinct plan_id) from output_plans semi join output_prices using(network,county)"
    ).fetchone()[0]
    stats["parquet_bytes"] = sum(p.stat().st_size for p in folder.glob("*.parquet"))
    return stats


def build(state, counts, large=False):
    start = time.monotonic()
    dest = STAGE / state
    if dest.exists():
        return
    with TemporaryDirectory(dir=data_directory(STAGE)) as temp:
        folder = Path(temp) / state
        folder.mkdir()
        old = previous(state)
        scan = scanner()
        with duckdb.connect(
            config={
                "threads": 10 if large else 6,
                "memory_limit": "49GB" if large else "24GB",
                "temp_directory": temp + "/spill",
                "max_temp_directory_size": "180GB" if large else "75GB",
            }
        ) as db:
            q = db.execute
            extra = load_sources(db, state, counts, scan)
            print(
                state,
                "inputs",
                sum(counts.values()),
                round(time.monotonic() - start),
                flush=True,
            )
            if extra:
                screen(db, Path(temp) if large else None)
                print(
                    state,
                    "kept",
                    q("select count(*) from kept").fetchone()[0],
                    round(time.monotonic() - start),
                    flush=True,
                )
                q(
                    "copy (from directory order by county,provider_id) to ? (format parquet,compression zstd)",
                    [str(folder / "providers.parquet")],
                )
            else:
                shutil.copyfile(old / "providers.parquet", folder / "providers.parquet")
            shutil.copyfile(old / "plans.parquet", folder / "plans.parquet")
            write_prices(db, folder, old, extra)
            stats = validate(db, state, folder, old, counts, scan)
            receipt = {
                "state": state,
                "counts": stats,
                "sha256": {
                    p.name: hashfile(p) for p in sorted(folder.glob("*.parquet"))
                },
            }
            (folder / "data.json").write_bytes(encode(receipt))
        folder.rename(dest)
    print(state, stats, round(time.monotonic() - start), flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("states", nargs="*")
    cli.add_argument("--follow", action="store_true")
    args = cli.parse_args()
    jobs = inputs()
    states = args.states or list(baseline()["states"])
    require(set(states) <= set(baseline()["states"]), "unexpected market")
    failed = []
    while states:
        missing = []
        ready = []
        for state in states:
            if (STAGE / state / "data.json").exists():
                continue
            files = {h: RESULTS / h / "count" for h, _, areas in jobs if state in areas}
            if not all(f.exists() for f in files.values()):
                missing.append(state)
                continue
            ready.append((state, {h: int(p.read_text()) for h, p in files.items()}))
        for state, counts in ready[:]:
            if sum(counts.values()) > 75000000:
                with reservation(290_000_000_000):
                    build(state, counts, large=True)
                ready.remove((state, counts))
        if ready:
            with (
                reservation(230_000_000_000, packaging=True),
                ThreadPoolExecutor(max_workers=2) as pool,
            ):
                tasks = {pool.submit(build, *job): job[0] for job in ready}
                for task in as_completed(tasks):
                    try:
                        task.result()
                    except (
                        duckdb.Error,
                        ValueError,
                        OSError,
                        subprocess.CalledProcessError,
                    ) as exc:
                        failed.append(tasks[task])
                        print("HOLD", tasks[task], repr(exc)[:360], flush=True)
        if missing and not args.follow:
            raise ValueError("waiting for screened sources " + str(missing))
        if missing:
            time.sleep(15)
        states = missing
    require(not failed, "held markets " + str(failed))


if __name__ == "__main__":
    main()
