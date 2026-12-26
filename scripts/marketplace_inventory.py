"""Audit December marketplace offerings without interpreting an absent rate as zero."""

import tempfile

import duckdb

from scripts.broad_coverage import STAGE, WORK, baseline
from scripts.wa_storage import data_directory, reservation


def inventory(db, state, folder):
    """One row per catalog listing. Exact route evidence does not verify participation."""
    for name in ("plans", "prices"):
        db.read_parquet(str(folder / f"{name}.parquet")).create_view(name, replace=True)
    wa = state == "WA"
    link = "link = 'verified'" if wa else "scope = 'single network'"
    evidence = "'WA catalog'" if wa else "evidence"
    db.execute(
        f"""
        create or replace temp table market as
        with local_rates as (
            select county, network, count(*) as price_rows,
                   count(*) filter (where basis = 'negotiated') as negotiated_rows,
                   count(*) filter (where {link}) as scoped_rows,
                   min(snapshot) as earliest, max(snapshot) as latest,
                   count(*) filter (where snapshot is null) as undated_rows
            from prices group by county, network
        ), routes as (select distinct network from local_rates)
        select ? as state, p.year, p.county, p.plan_id, p.carrier, p.network,
               p.network_name, {evidence} as route_evidence,
               case when p.network is null then 'missing route'
                    when r.network is null then 'no prices on network'
                    when l.network is null then 'no local prices'
                    else 'priced' end as status,
               l.price_rows, l.negotiated_rows, l.scoped_rows,
               l.earliest, l.latest, l.undated_rows
        from plans p left join routes r on p.network=r.network
        left join local_rates l on p.network=l.network and p.county=l.county
    """,
        [state],
    )


def run():
    with (
        reservation(500_000_000) as root,
        duckdb.connect(
            config={
                "threads": 6,
                "memory_limit": "4GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        out = tempfile.mkdtemp(
            prefix="inventory-", dir=data_directory(root / "reports")
        )
        print(out, flush=True)
        markets = {state: STAGE / state for state in baseline()["states"]}
        markets["WA"] = WORK / "published-WA"
        if len(markets) != 51:
            raise ValueError("Incomplete release")
        for i, (state, folder) in enumerate(sorted(markets.items())):
            inventory(db, state, folder)
            if not i:
                db.execute("create table listings as from market limit 0")
            db.execute("insert into listings from market")
        db.execute(f"copy listings to '{out}/listings.parquet' (compression zstd)")
        db.execute(f"""copy (
            select state, year, carrier, network, network_name, route_evidence, status,
                   count(*) as offerings, count(distinct plan_id) as plans,
                   count(distinct county) as counties
            from listings group by all order by offerings desc, state, carrier, network
        ) to '{out}/routes.csv' (header)""")
        totals = db.execute("""
            select sum(n), sum(local_count), count(*), countif(local_count>0)
            from (select state, plan_id, count(*) n, countif(status='priced') local_count
                  from listings where year=2027 group by state, plan_id)
        """).fetchone()
        if totals != (124887, 58569, 5384, 3474):
            raise ValueError(f"December baseline mismatch {totals}")
        print(totals)
        print(
            db.execute("""select status, route_evidence, count(*),
            countif(scoped_rows>0), countif(negotiated_rows>0)
            from listings where year=2027 group by all order by 3 desc""").fetchall()
        )
        print(
            db.execute("""select state,carrier,status,count(*) n from listings
            where year=2027 and status!='priced' group by all order by n desc limit 15""").fetchall()
        )


if __name__ == "__main__":
    run()
