"""Local-only, additive professional fee schedules from typed NPI rosters."""

import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from scripts.broad_release import ORDER, scanner
from scripts.marketplace_billing import DAY, MARKETS, READER, codes, medical_route, read
from scripts.national_prices import calculate
from scripts.national_registry import REG
from scripts.national_release import hashfile, practice_labels
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


def roster(db, state):
    # The rendering NPI and the organization's billing NPI must be in this
    # same disclosure group and registered in the same county. Require at
    # least one local clinician at the billing ZIP, keeping the whole county
    # roster for the Washington specialty denominator.
    db.execute(
        """create temp table members as
        with local as (
         select distinct p.provider_group_id,p.npi,p.tin,upper(trim(b.organization)) practice,
            b.county,b.postal as billing_zip,a.postal as clinician_zip,upper(trim(a.city)) city
         from disclosed p join registry a using(npi)
         join registry b on p.tin=b.npi and a.county=b.county
         where p.tin_type='npi' and p.business_name='' and b.kind='2' and a.kind='1'
           and a.state=? and b.state=? and b.county is not null and length(trim(b.organization))>2
           and regexp_full_match(b.postal,'[0-9]{5}') and regexp_full_match(p.tin,'1[0-9]{9}')
           and regexp_full_match(p.npi,'1[0-9]{9}')
        )
        select * from local qualify bool_or(billing_zip=clinician_zip)
              over(partition by provider_group_id,tin,county)""",
        [state, state],
    )


def prepare(db, state, source, tmp, *, linked_only=False):
    q = db.execute
    for table, name in [
        ("providers", "all_disclosed" if linked_only else "disclosed"),
        ("rates", "terms"),
        ("rate_providers", "refs"),
    ]:
        db.read_parquet(str(source / (table + ".parquet"))).create_view(name)
    if linked_only:
        q(
            "create temp table disclosed as from all_disclosed semi join refs using(provider_group_id)"
        )
    q(
        "create temp table registry as from read_parquet(?) where state=? and county is not null",
        [str(REG / "registry.parquet"), state],
    )
    roster(db, state)
    q("""create temp table unresolved as select distinct rate_group_id from refs
          anti join disclosed using(provider_group_id)""")
    # Never propagate part of a rate block with a missing group or an
    # alternative payment basis.
    q("""create temp table approved as select rate_group_id from terms anti join unresolved using(rate_group_id)
        group by 1 having bool_and(coalesce(negotiation_arrangement='ffs' and setting in ('outpatient','both')
        and negotiated_type='fee schedule' and billing_class='professional'
        and isfinite(negotiated_rate) and negotiated_rate>=0.20 and try_cast(expiration_date as date)>=date '2026-12-25'
        and regexp_full_match(expiration_date,'[0-9]{4}-[0-9]{2}-[0-9]{2}'),false))""")
    for name, select in [
        ("rates", "from terms semi join approved using(rate_group_id)"),
        ("rate_providers", "from refs semi join approved using(rate_group_id)"),
        (
            "providers",
            "select distinct provider_group_id,practice as business_name,tin,npi from members",
        ),
    ]:
        q(
            "copy (" + select + ") to ? (format parquet,compression zstd)",
            [str(tmp / (name + ".parquet"))],
        )
    calculate(db, state, tmp, tmp / "units.parquet", False, codes=codes())
    q(
        """create temp table raw as select * from read_parquet(?) semi join routes using(county)""",
        [str(tmp / "units.parquet")],
    )
    return q("""select (select count(*) from unresolved),count(distinct tin),count(distinct npi)
        from members""").fetchall()[0]


def supplement(db, route, work):
    q = db.execute
    scan = scanner()
    q("update raw set role='speech-care' where role='speech'")
    allowed = set(codes())
    for code, role in q("select distinct code,role from raw").fetchall():
        require(code in allowed, "Unexpected code")
        scan.string(role)
    practice_labels(db, scan)
    # A display label cannot resolve a collision with a prior provider ID.
    # Skip these names, as well as multiple legal names with one label.
    q("""create temp table clean as with usable as (
        select distinct county,org,provider,city from raw join names using(practice)
        where regexp_matches(city,'[A-Za-z]') and not regexp_matches(city,'[0-9@]')
        and not regexp_matches(lower(provider),'veterans|vamc')
    ) select * from usable anti join original_providers using(county,provider)
    qualify count(*) over(partition by county,provider)=1""")
    for (city,) in q("select distinct city from clean").fetchall():
        scan.string(city)
    q("""create temp table kept as select county,org,provider,city,code,role,modifier,basis,cents
        from raw join clean using(county,org,city)
        window w as (partition by code,role,modifier,basis)
        qualify cents between median(cents) over w/5 and median(cents) over w*3""")
    q("""create temp table directory as
      select county,org,provider,city,(coalesce(high,-1)+row_number() over(partition by county order by org))::integer provider_id
      from (select distinct county,org,provider,city from kept)
      left join (select county,max(provider_id) high from original_providers group by county) using(county)""")
    require(
        not q(
            "select 1 from directory group by county,org having count(*)>1 limit 1"
        ).fetchall(),
        "Ambiguous practice",
    )
    q(
        """create temp table additions as select code,network,county,provider_id,basis,role,modifier,
      [cents] as cents,?::date as snapshot,'provider scope unverified' as scope,[?] as sources
      from kept join directory using(county,org,provider,city) join routes using(county)""",
        [DAY, route["digest"]],
    )
    require(
        not q("""select 1 from additions group by code,network,county,provider_id,basis,role,modifier
        having count(*)>1 limit 1""").fetchall(),
        "Duplicate unit",
    )
    # Private provider provenance stays outside the state bundle.
    q(
        """copy (select county,provider_id,list(distinct tin order by tin) billing_npis,
        list(distinct npi order by npi) roster_npis from directory d join members m using(county)
        where d.org='n'||m.practice group by all order by county,provider_id)
        to ? (compression zstd)""",
        [str(work / "roster.parquet")],
    )
    q(
        "copy (from additions order by " + ORDER + ") to ? (compression zstd)",
        [str(work / "added.parquet")],
    )


def build(job):
    prior, out, state = job
    route = medical_route(state)
    src = prior / state
    dest = data_directory(out / state)
    work = data_directory(out / "private" / state)
    folder = ROOT / "normalized/national-coverage/billing" / hashfile(READER)
    read((folder, route))
    meta = json.loads((src / "snapshot.json").read_bytes())
    for name, sha in meta["sha256"].items():
        require(hashfile(src / name) == sha, "Prior bundle changed")
    with (
        tempfile.TemporaryDirectory(dir=work) as tmp,
        duckdb.connect(
            config={
                "threads": 3,
                "memory_limit": "10GB",
                "temp_directory": tmp,
                "max_temp_directory_size": "6GB",
            }
        ) as db,
    ):
        q = db.execute
        for table in ("plans", "providers", "prices"):
            db.read_parquet(str(src / (table + ".parquet"))).create_view(
                "original_" + table
            )
        q(
            """create temp table routes as with known as (
          select distinct network from original_prices where sources=[?])
          select distinct county,network from original_plans semi join known using(network)
          qualify bool_and(plan_id in (from unnest(?)) and evidence in ('exact','exact disclosure ID, inferred network continuity'))
          over(partition by network)""",
            [route["digest"], route["plans"]],
        )
        require(q("select count(*) from routes").fetchall()[0][0] > 0, "Missing routes")
        stats = prepare(db, state, folder / route["digest"], Path(tmp))
        supplement(db, route, work)
        n, pr, codes_added, counties = (
            q("""select count(*),count(distinct (county,provider_id)),
          count(distinct code),count(distinct county) from additions""").fetchall()[0]
        )
        print(state, stats, n, pr, codes_added, counties, flush=True)
        require(n and pr, "No usable professional units")
        for name in ("plans.parquet", "catalog.parquet", "counties.json"):
            shutil.copyfile(src / name, dest / name)
            require(hashfile(dest / name) == meta["sha256"][name], "Catalog drift")
        q(
            """copy (from original_providers union all select county,provider_id,provider,city from directory
            order by county,provider_id) to ? (compression zstd)""",
            [str(dest / "providers.parquet")],
        )
        q("set threads=1")
        q(
            "copy (from original_prices union all from additions order by "
            + ORDER
            + ") to ? (compression zstd)",
            [str(dest / "prices.parquet")],
        )
        for table in ("providers", "prices"):
            db.read_parquet(str(dest / (table + ".parquet"))).create_view(
                "final_" + table
            )
        require(
            not q(
                "from final_prices anti join final_providers using(county,provider_id) limit 1"
            ).fetchall(),
            "Unlinked price",
        )
        require(
            not q(
                "select 1 from final_providers group by county,provider_id having count(*)>1 limit 1"
            ).fetchall(),
            "Reused ID",
        )
        q("set threads=3")
        for lo, hi in zip(range(0, 100, 5), range(5, 105, 5)):
            a, b = f"{lo:02}", f"{hi:02}" if hi < 100 else "ZZ"
            require(
                not q(
                    """(from original_prices where code>=? and code<? union all from additions where code>=? and code<?)
                except all from final_prices where code>=? and code<? limit 1""",
                    [a, b] * 3,
                ).fetchall(),
                "Price drift",
            )
        counts = dict(meta["counts"])
        counts["prices"], counts["codes"], counts["counties"] = q(
            "select count(*),count(distinct code),count(distinct county) from final_prices"
        ).fetchall()[0]
        counts["providers"] = q("select count(*) from final_providers").fetchall()[0][0]
        require(
            counts["prices"] == meta["counts"]["prices"] + n
            and counts["providers"] == meta["counts"]["providers"] + pr,
            "Count drift",
        )
        receipt = {
            "state": state,
            "private": True,
            "counts": counts,
            "billing": {
                "added": n,
                "providers": pr,
                "codes": codes_added,
                "counties": counties,
                "source": route["digest"],
                "held_blocks": stats[0],
            },
            "sha256": {f.name: hashfile(f) for f in dest.iterdir()},
        }
        (dest / "snapshot.json").write_text(json.dumps(receipt, indent=2))
        (work / "evidence.json").write_text(
            json.dumps(
                {
                    "route": route,
                    "prior": hashfile(src / "snapshot.json"),
                    "files": {
                        f.name: hashfile(f) for f in work.iterdir() if f.is_file()
                    },
                },
                indent=2,
            )
        )
        return state, receipt


def reconcile_batch(batch_dir, db, score_dir=None, states=None):
    """Reconcile extracted billing-batch outputs against NPPES and exact 2027 offerings."""
    from scripts.marketplace_basket import basket

    batch_path = Path(batch_dir)
    if score_dir is None:
        score_dir = Path(
            db.execute("select version from imported where name='score'").fetchone()[0]
        )
    else:
        score_dir = Path(score_dir)
    services_parquet = score_dir / "services.parquet"
    require(services_parquet.is_file(), f"Missing services.parquet in {score_dir}")
    basket_codes = sorted({r[0] for r in basket() if len(r[0]) == 5 and not r[0].startswith("D")})
    allowed_states = {s.upper() for s in states} if states else None

    db.execute("""
        create table if not exists billing_batch_unit(
            state text,
            county text,
            plan text,
            network text,
            code text,
            basis text,
            sha text,
            practices integer,
            new_service integer,
            primary key(state, county, plan, network, code, sha)
        ) without rowid
    """)
    db.execute(
        "create index if not exists billing_batch_new on billing_batch_unit(new_service, plan, county, code)"
    )

    summary = []
    for sub in sorted(batch_path.iterdir()):
        audit_file = sub / "audit.json"
        if not sub.is_dir() or not audit_file.is_file():
            continue
        audit = json.loads(audit_file.read_bytes())
        route = audit.get("route") or {}
        state = str(route.get("state") or "").upper()
        digest = str(route.get("digest") or sub.name)
        if not state or (allowed_states and state not in allowed_states):
            continue
        offerings = db.execute(
            """select distinct o.county, o.plan, o.network
               from evidence e join offering o on o.plan=e.plan
               where e.sha=? and o.state=? and o.basis='exact' and o.network is not null""",
            (digest, state),
        ).fetchall()
        if not offerings:
            summary.append(
                {"state": state, "digest": digest, "status": "no_exact_offerings"}
            )
            continue
        for fname, expected_sha in (audit.get("hashes") or {}).items():
            fpath = sub / fname
            if fpath.is_file():
                require(hashfile(fpath) == expected_sha, f"Drift in {fpath}")
        with (
            tempfile.TemporaryDirectory() as tmp,
            duckdb.connect(
                config={
                    "threads": 3,
                    "memory_limit": "8GB",
                    "temp_directory": tmp,
                    "max_temp_directory_size": "4GB",
                }
            ) as conn,
        ):
            q = conn.execute
            for table, name in [
                ("providers", "all_disclosed"),
                ("rates", "terms"),
                ("rate_providers", "refs"),
            ]:
                conn.read_parquet(str(sub / (table + ".parquet"))).create_view(name)
            q(
                "create temp table disclosed as from all_disclosed semi join refs using(provider_group_id)"
            )
            q(
                "create temp table registry as from read_parquet(?) where state=? and county is not null",
                [str(REG / "registry.parquet"), state],
            )
            roster(conn, state)
            q("""create temp table unresolved as select distinct rate_group_id from refs
                 anti join disclosed using(provider_group_id)""")
            q(
                """create temp table approved as select rate_group_id from terms anti join unresolved using(rate_group_id)
                group by 1 having bool_and(coalesce(
                    negotiation_arrangement='ffs'
                    and setting in ('outpatient','both')
                    and negotiated_type in ('fee schedule','negotiated')
                    and billing_class='professional'
                    and isfinite(negotiated_rate) and negotiated_rate>=0.20
                    and try_cast(expiration_date as date)>=date '2026-12-25'
                    and regexp_full_match(expiration_date,'[0-9]{4}-[0-9]{2}-[0-9]{2}'),
                    false
                ))"""
            )
            q("create temp table basket_codes(code varchar)")
            conn.executemany(
                "insert into basket_codes values(?)", [(c,) for c in basket_codes]
            )
            q("create temp table exact_offers(county varchar, plan varchar, network varchar)")
            conn.executemany("insert into exact_offers values(?,?,?)", offerings)
            q(
                """create temp table existing_svc as
                   select distinct county, network, code
                   from read_parquet(?)
                   where state=?""",
                [str(services_parquet), state],
            )
            q(
                """create temp table unit_prices as
                   select m.county, t.billing_code as code, t.negotiated_type as basis,
                          m.tin, round(median(t.negotiated_rate) * 100)::bigint as cents
                   from terms t
                   semi join approved using(rate_group_id)
                   semi join basket_codes bc on bc.code = t.billing_code
                   join refs r using(rate_group_id)
                   join members m using(provider_group_id)
                   where t.billing_code_type in ('CPT', 'HCPCS')
                     and coalesce(t.modifiers, '') = ''
                   group by 1, 2, 3, 4"""
            )
            q(
                """create temp table filtered_units as
                   select county, code, basis, count(distinct tin)::integer as practices
                   from (
                     select county, code, basis, tin, cents,
                            median(cents) over(partition by code, basis) as med
                     from unit_prices
                   )
                   where cents between med / 5 and med * 3
                   group by 1, 2, 3"""
            )
            rows = q(
                """select ? as state, o.county, o.plan, o.network, u.code,
                          u.basis, ? as sha, u.practices,
                          case when e.code is null then 1 else 0 end as new_service
                   from exact_offers o
                   join filtered_units u using(county)
                   left join existing_svc e using(county, network, code)""",
                [state, digest],
            ).fetchall()
        with db:
            db.execute(
                "delete from billing_batch_unit where state=? and sha=?",
                (state, digest),
            )
            db.executemany(
                "insert or replace into billing_batch_unit values(?,?,?,?,?,?,?,?,?)",
                rows,
            )
        new_units = sum(r[8] for r in rows)
        new_offerings = len({(r[2], r[1]) for r in rows if r[8]})
        summary.append(
            {
                "state": state,
                "digest": digest,
                "network": route.get("network", ""),
                "status": "reconciled",
                "total_units": len(rows),
                "new_units": new_units,
                "improved_offerings": new_offerings,
            }
        )
    receipt_path = batch_path / "batch-reconcile.json"
    receipt_path.write_text(json.dumps(summary, indent=2))
    return summary


def run(prior):
    with reservation(42_000_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="billing-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        print(out, flush=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = dict(pool.map(build, [(prior, out, s) for s in MARKETS]))
        (out / "manifest.json").write_text(json.dumps(results, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", nargs="?", type=Path)
    parser.add_argument("--from-batch", type=Path)
    parser.add_argument("--inventory-db", type=Path)
    parser.add_argument("--state", action="append", dest="states")
    args = parser.parse_args()
    if args.from_batch:
        from scripts.marketplace_discovery import DEST, open_db

        db_path = args.inventory_db or (DEST / "inventory.sqlite")
        db = open_db(db_path)
        try:
            summary = reconcile_batch(args.from_batch, db, states=args.states)
            print(json.dumps(summary, indent=2), flush=True)
        finally:
            db.close()
    elif args.prior:
        run(args.prior)
    else:
        parser.error("Provide either prior bundle path or --from-batch")


if __name__ == "__main__":
    main()
