"""Merge reviewed private supplements into standalone, unpublished state candidates."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_release import ORDER
from scripts.marketplace_continuity import continuity
from scripts.marketplace_scorecard import score
from scripts.national_breadth import STAGE
from scripts.national_catalog import DEST
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def remap(db):
    q = db.execute
    q("""create temp table mapping as
        with existing as (
           select e.county,e.provider_id as old_id,b.provider_id,b.provider,b.city
           from extra e join base b using(county,org,provider,city)
        ), fresh as (
           select e.county,e.provider_id as old_id,
             (coalesce(last_id,-1)+row_number() over(partition by county order by org))::int provider_id,
             e.provider,e.city
           from extra e anti join base using(county,org)
           left join (select county,max(provider_id) last_id from base group by county) using(county)
        ) from existing union all from fresh""")
    for col in ("provider_id", "old_id"):
        require(
            not q(
                f"select county,{col} from mapping group by all having count(*)>1 limit 1"
            ).fetchone(),
            "Provider collision",
        )
    return q(
        "select count(*) from extra anti join mapping on extra.county=mapping.county and extra.provider_id=old_id"
    ).fetchone()[0]


def merged(db, state, folder, identity, out, *, source_root=STAGE):
    q = db.execute
    for label, source in [("base", source_root / state), ("extra", folder)]:
        path = identity / f"{state}-{label}.parquet"
        receipt = json.loads(path.with_suffix(".json").read_bytes())
        require(
            receipt
            == {
                "source": hashfile(source / "providers.parquet"),
                "map": hashfile(path),
            },
            "Stale mapping",
        )
        q(f"create temp view {label} as from read_parquet('{path}')")
    held = remap(db)
    q(
        """copy (select * exclude(org) from base union all
         select county,provider_id,provider,city from mapping anti join base using(county,provider_id)
         order by county,provider_id) to ? (format parquet,compression zstd)""",
        [str(out / "providers.parquet")],
    )
    q(
        """create temp table new_prices as select r.* replace(m.provider_id as provider_id)
         from read_parquet(?) r join mapping m on m.county=r.county and m.old_id=r.provider_id""",
        [str(folder / "prices.parquet")],
    )
    require(
        not q("from new_prices semi join original using(network) limit 1").fetchone(),
        "Network collision",
    )
    q("set threads=1")
    q(
        f"""copy (from original union all from new_prices order by {ORDER})
        to ? (format parquet,compression zstd)""",
        [str(out / "prices.parquet")],
    )
    q("set threads=6")
    return held


def state_bundle(db, state, folder, identity, root, *, prior=None):
    q = db.execute
    source_root = prior or STAGE
    source = source_root / state
    out = data_directory(root / state)
    meta = json.loads(
        (source / ("snapshot.json" if prior else "data.json")).read_bytes()
    )
    for name, digest in meta["sha256"].items():
        require(hashfile(source / name) == digest, "Changed release " + name)
    db.read_parquet(str(source / "prices.parquet")).create_view("original")
    db.read_parquet(str(source / "plans.parquet")).create_view("original_plans")
    held = 0
    if folder:
        q(
            "create temp table routes as select county,plan_id,network,evidence from read_parquet(?)",
            [str(folder / "plans.parquet")],
        )
        held = merged(db, state, folder, identity, out, source_root=source_root)
    else:
        q(
            "create temp table routes as select county,plan_id,network,evidence from continuity where state=?",
            [state],
        )
        for name in ("prices.parquet", "providers.parquet"):
            shutil.copyfile(source / name, out / name)
            require(hashfile(out / name) == meta["sha256"][name], "Copy drift")
    require(
        not q("""from routes anti join (from original_plans where year=2027 and network is null)
        using(county,plan_id) limit 1""").fetchone(),
        "Overlapping routes",
    )
    q(
        """copy (select p.* replace(coalesce(r.network,p.network) as network,
          coalesce(r.evidence,p.evidence) as evidence)
          from original_plans p left join routes r on p.year=2027
          and p.plan_id=r.plan_id and p.county=r.county order by p.county,p.year,p.plan_id,p.ordinal)
          to ? (format parquet,compression zstd)""",
        [str(out / "plans.parquet")],
    )
    for table in ("plans", "prices", "providers"):
        path = out / (table + ".parquet")
        q(f"create temp view final_{table} as from read_parquet('{path}')")
        require(
            q(
                """select bool_and(compression='ZSTD'),bool_or(contains(encodings,'DICTIONARY'))
            from parquet_metadata(?)""",
                [str(path)],
            ).fetchone()
            == (True, True),
            "Encoding " + table,
        )
    require(
        not q("""(select * exclude(network,evidence) from original_plans except all
        select * exclude(network,evidence) from final_plans)
        limit 1""").fetchone(),
        "Plan field drift",
    )
    require(
        not q("""(from original_plans where network is not null or year<>2027 except all
        from final_plans) limit 1""").fetchone(),
        "Lost plans",
    )
    if folder:
        require(
            not q("""from final_prices anti join final_providers using(county,provider_id)
                      limit 1""").fetchone(),
            "Orphan practice",
        )
        # Compare full rows in bounded code ranges, including list-valued amounts and provenance.
        for i in range(0, 100, 5):
            lo, hi = f"{i:02}", f"{i + 5:02}" if i < 95 else "ZZ"
            require(
                not q(
                    """(from original where code>=? and code<? union all
                    from new_prices where code>=? and code<?) except all
                    from final_prices where code>=? and code<? limit 1""",
                    [lo, hi] * 3,
                ).fetchone(),
                "Price loss",
            )
    counts = {
        t: q("select count(*) from final_" + t).fetchone()[0]
        for t in ("plans", "prices", "providers")
    }
    require(
        counts["plans"] == meta["counts"]["plans"]
        and counts["prices"]
        == meta["counts"]["prices"]
        + (q("select count(*) from new_prices").fetchone()[0] if folder else 0),
        "Count drift",
    )
    counts["codes"], counts["counties"] = q(
        "select count(distinct code),count(distinct county) from final_prices"
    ).fetchone()
    counts["new_offerings"], counts["new_plans"] = (
        q("""select count(*),count(distinct plan_id)
       from routes semi join final_prices using(network,county)""").fetchone()
    )
    counts["held_providers"] = held
    catalog = json.loads((DEST / "index.json").read_bytes())["states"][state]
    for name in ("counties.json", "catalog.parquet"):
        shutil.copyfile(DEST / state / name, out / name)
        require(hashfile(out / name) == catalog["sha256"][name], "Catalog drift")
    receipt = {
        "state": state,
        "private": True,
        "counts": counts,
        "sha256": {p.name: hashfile(p) for p in out.iterdir()},
    }
    (out / "snapshot.json").write_text(json.dumps(receipt, indent=2))
    print(state, counts, flush=True)
    return receipt


def run(identity, inventory, folders):
    with reservation(80_000_000_000) as root:
        dest = data_directory(
            tempfile.mkdtemp(
                prefix="combined-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        print(dest, flush=True)
        with duckdb.connect(
            config={
                "threads": 6,
                "memory_limit": "10GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db:
            score(db, inventory, folders)
            states = {s: None for s, _, _ in continuity(db)}
            db.execute(
                "copy continuity to ? (format parquet,compression zstd)",
                [str(dest / "continuity.parquet")],
            )
        for f in folders:
            state = json.loads((f / "manifest.json").read_bytes())["state"]
            require(state not in states, "Duplicate state")
            states[state] = f
        reports = {}
        for state, folder in states.items():
            with (
                tempfile.TemporaryDirectory(dir=dest) as scratch,
                duckdb.connect(
                    config={
                        "threads": 6,
                        "memory_limit": "22GB",
                        "temp_directory": scratch,
                        "max_temp_directory_size": "45GB",
                    }
                ) as db,
            ):
                db.read_parquet(str(dest / "continuity.parquet")).create_view(
                    "continuity"
                )
                reports[state] = state_bundle(db, state, folder, identity, dest)
        (dest / "manifest.json").write_text(json.dumps(reports, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("identity", type=Path)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("folders", type=Path, nargs="+")
    run(**vars(parser.parse_args()))
