"""Read back private supplements and score only formerly missing offerings."""

import argparse
import json
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_product import EVIDENCE, REVIEWS, SCOPE, evidence
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


def require_preserved(db, original):
    """Check exact rows, including practice identities and individual amount lists."""
    for table in ("plans", "providers", "prices"):
        path = str(original / (table + ".parquet"))
        require(
            not db.execute(
                f"""(from read_parquet(?) except all from {table})
            limit 1""",
                [path],
            ).fetchone(),
            "Lost original " + table,
        )


def check(db, folder, originals):
    q = db.execute
    manifest = json.loads((folder / "manifest.json").read_bytes())
    state = manifest["state"]
    review = REVIEWS[state]
    ids, updated, url = evidence(
        ROOT / "cache/national-coverage" / (review.index_sha + ".json"), review
    )
    require(
        manifest["source"] == url
        and manifest["digest"] == review.digest
        and manifest["index_sha256"] == review.index_sha
        and manifest["index"] == review.index,
        "Source drift",
    )
    for name in ("plans", "prices", "providers"):
        path = folder / (name + ".parquet")
        require(hashfile(path) == manifest["sha256"][path.name], "Changed " + name)
        db.read_parquet(str(path)).create_view(name, replace=True)
    if originals:
        require_preserved(db, originals[state])
    require(
        not q(
            """from prices where scope is distinct from ? or sources is distinct from [?]
        or snapshot is distinct from ? or network is distinct from ?
        or coalesce(len(cents),0)=0 or list_min(cents)<20 limit 1""",
            [SCOPE, review.digest, updated, manifest["network"]],
        ).fetchone(),
        "Price evidence",
    )
    require(
        not q(
            """from plans where year is distinct from 2027 or evidence is distinct from ?
        or network is distinct from ? limit 1""",
            [EVIDENCE, manifest["network"]],
        ).fetchone(),
        "Plan evidence",
    )
    require(
        not q(
            """from prices anti join plans using(county,network) limit 1"""
        ).fetchone(),
        "Orphan network",
    )
    require(
        not q(
            """from prices anti join providers using(county,provider_id) limit 1"""
        ).fetchone(),
        "Orphan practice",
    )
    require(
        not q("""select county,provider_id from providers group by all having count(*)>1
        limit 1""").fetchone(),
        "Duplicate practice",
    )
    q(
        """create or replace temp table expected as
         select county,plan_id from baseline where state=? and status='missing route'
         and plan_id in (from unnest(?))""",
        [state, ids],
    )
    require(
        not q("""(select county,plan_id from plans except all from expected)
        union all (from expected except all select county,plan_id from plans) limit 1""").fetchone(),
        "Unexpected change in plan scope",
    )
    q(
        """insert into additions select ?,county,plan_id from plans
         semi join prices using(county,network)""",
        [state],
    )
    result = q(
        """select count(*),count(distinct plan_id),count(distinct county)
                  from additions where state=?""",
        [state],
    ).fetchone()
    require(
        result
        == tuple(manifest[k] for k in ("priced_offerings", "priced_plans", "counties")),
        "Supplement counts",
    )
    return state, {
        "offerings": result[0],
        "plans": result[1],
        "counties": result[2],
        "codes": q("select count(distinct code) from prices").fetchone()[0],
        "rows": dict(q("select basis,count(*) from prices group by basis").fetchall()),
        "manifest": hashfile(folder / "manifest.json"),
    }


def score(db, inventory, folders, originals=None):
    q = db.execute
    q(
        "create temp table baseline as from read_parquet(?) where year=2027",
        [str(inventory)],
    )
    q("""create temp table additions(state varchar,county varchar,plan_id varchar,
         primary key(state,county,plan_id))""")
    markets = dict(check(db, folder, originals) for folder in folders)
    fields = (
        "offerings",
        "plans",
        "before_offerings",
        "after_offerings",
        "before_plans",
        "after_plans",
    )
    totals = q("""select count(*),count(distinct (b.state,b.plan_id)),
        countif(status='priced'),countif(status='priced' or a.plan_id is not null),
        count(distinct (b.state,b.plan_id)) filter(status='priced'),
        count(distinct (b.state,b.plan_id)) filter(status='priced' or a.plan_id is not null)
        from baseline b left join additions a using(state,county,plan_id)""").fetchone()
    require(totals[:3] == (124887, 5384, 58569) and totals[4] == 3474, "Baseline drift")
    return dict(
        zip(fields, totals),
        markets=markets,
        inventory=hashfile(inventory),
        evidence=EVIDENCE,
        scope=SCOPE,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("inventory", type=Path)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--originals", nargs="+", type=Path)
    args = parser.parse_args()
    originals = {
        json.loads((p / "manifest.json").read_bytes())["state"]: p
        for p in args.originals or []
    }
    with (
        reservation(10_000_000) as root,
        duckdb.connect(
            config={
                "threads": 4,
                "memory_limit": "2GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        result = score(db, args.inventory, args.folders, originals)
        with tempfile.NamedTemporaryFile(
            mode="w",
            prefix="coverage-",
            suffix=".json",
            dir=data_directory(root / "reports"),
            delete=False,
        ) as out:
            json.dump(result, out, indent=2)
            print(out.name, result)
