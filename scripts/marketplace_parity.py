"""Compare real candidate price queries across Python and website readers offline."""

import argparse
import json
import subprocess
from pathlib import Path

from benefitpredict import Dataset
from scripts.national_release import hashfile
from scripts.national_verify import require


def samples(dataset, added=None):
    with dataset.connect() as db:
        selected = db.execute("""select plan_id,county,code from (
          select plan_id,county,code,count(distinct provider_id) as choices
          from plans join prices using(county,network)
          where year=2027 and evidence in ('inferred product match','exact disclosure ID, inferred network continuity')
          and code in ('99213','85025','99203','90834','73721','83036') and basis='negotiated'
          group by all)
          qualify row_number() over(partition by code order by choices desc,county,plan_id)=1
          order by code""").fetchall()
        selected.extend(
            db.execute("""select plan_id,county,code from (
             select plan_id,county,network,code,basis,count(distinct provider_id) choices
             from plans join prices using(county,network)
             where year=2027 and starts_with(plan_id,'78124NY') and evidence='inferred product match'
             and (code in ('99213','85025','99203','90834','73721','83036') or basis='negotiated')
             group by all)
             qualify row_number() over(partition by network,basis order by choices desc,county,plan_id,code)=1
             order by plan_id,county,code""").fetchall()
        )
        if added and added.is_file():
            fees = db.execute(
                """select plan_id,county,code from (
                select plan_id,county,network,code,count(distinct provider_id) choices
                from plans join read_parquet(?) using(county,network)
                where year=2027 and code in ('99213','90834','99203') and basis='fee schedule'
                group by all)
                qualify row_number() over(partition by network,code order by choices desc,county,plan_id)=1
                order by plan_id,county,code""",
                [str(added)],
            ).fetchall()
            require(bool(fees), "No new fee samples")
            selected.extend(fees)
    require(bool(selected), "No additional plan to test")
    for pid, county, code in selected:
        query = {"county": county, "year": 2027, "plan_id": pid}
        (plan,) = dataset.plans(**query)
        zip_code = plan["zips"][0] if plan["zips"] else None
        stats = dataset.price_availability(code, **query, zip_code=zip_code)
        rows = [
            [
                p["provider_id"],
                p["provider"],
                p["city"],
                p["basis"],
                p["role"],
                p["modifier"],
                p["cents"],
                p["snapshot"].isoformat(),
                p["scope"],
                p["sources"],
            ]
            for p in dataset.prices(code, **query)
        ]
        yield {
            "county": county,
            "year": 2027,
            "code": code,
            "planId": pid,
            "zip": zip_code,
            "evidence": stats["evidence"],
            "organizations": stats["organizations"],
            "comparable": stats["comparable_organizations"],
            "rows": rows,
        }


def run(candidate, states):
    preview = candidate.parent / ("preview-" + candidate.name)
    for state in states or json.loads((candidate / "manifest.json").read_bytes()):
        folder = preview / state
        proof = json.loads((folder / "checked.json").read_bytes())
        require(
            proof["snapshot"] == hashfile(candidate / state / "snapshot.json"),
            "Wrong candidate",
        )
        data = list(
            samples(
                Dataset(candidate / state),
                candidate / "private" / state / "added.parquet",
            )
        )
        subprocess.run(
            ["node", "scripts/marketplace_parity.mjs", folder],
            input=json.dumps(data),
            text=True,
            check=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("states", nargs="*")
    run(**vars(parser.parse_args()))
