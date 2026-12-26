"""Link private facility units only through prior single-source state routes."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_discovery import DEST
from scripts.marketplace_workers import admissions
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.wa_storage import data_directory, reservation


def run(report, combined, recovered=None, build=None):
    with (
        reservation(1_000_000_000),
        duckdb.connect(
            config={
                "threads": 3,
                "memory_limit": "3GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        out = Path(
            tempfile.mkdtemp(prefix="admission-links-", dir=data_directory(DEST))
        )
        q = db.execute
        q(
            "create table mappings(state varchar,sha varchar,network varchar,scope varchar)"
        )
        paths = []
        if recovered:
            from concurrent.futures import ThreadPoolExecutor

            from scripts.marketplace_hospital_counties import INPUTS
            from scripts.marketplace_workers import hospital
            from scripts.national_registry import REG
            from scripts.national_verify import require

            audit = json.loads((recovered / "evidence.json").read_bytes())
            matches = recovered / "matches.parquet"
            require(
                audit["inputs"] == {p.name: h for p, h in INPUTS.items()}
                and hashfile(matches) == audit["sha256"]
                and hashfile(REG / "registry.parquet") == audit["registry"],
                "County input drift",
            )
            folder = data_directory(out / "hospitals")
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(
                    pool.map(
                        lambda r: hospital(
                            r, build / "rates-us/hospitals.csv", folder, matches
                        ),
                        admissions(),
                    )
                )
            (out / "geography.json").write_text(
                json.dumps(
                    {"crosswalk": str(recovered), "audit": audit, "results": results}
                )
            )
        else:
            folder = DEST / "hospitals"
        for r in admissions():
            state, sha = r["state"], r["digest"]
            path = folder / (sha + ".parquet")
            paths.append(str(path))
            if state == "WA":
                continue
            base = combined if (combined / state / "prices.parquet").exists() else STAGE
            routes = q(
                "select distinct network,scope from read_parquet(?) where sources=[?]",
                [str(base / state / "prices.parquet"), sha],
            ).fetchall()
            if len(routes) == 1:
                q("insert into mappings values(?,?,?,?)", [state, sha, *routes[0]])
        db.read_parquet(paths).create_view("units")
        for name in ("measures", "basket", "services"):
            db.read_parquet(str(report / (name + ".parquet"))).create_view(name)
        q("""create table offerings as select distinct m.state,m.county,m.plan_id,m.network,m.evidence,
            x.scope,x.sha,u.code,b.code is not null as basket_unit,m.local_services,
            exists(select 1 from services s where s.state=m.state and s.county=m.county
            and s.network=m.network and s.code=u.code) as prior
            from measures m join mappings x using(state,network)
            join units u on x.sha=u.sha and m.state=u.state and m.county=u.county
            left join basket b on u.code=b.code where m.candidate""")
        result = q("""select state,evidence,scope,count(distinct plan_id) plans,count(distinct (plan_id,county)) offerings,
            count(*) units,countif(basket_unit and not prior) new_basket_pairs,
            count(distinct (plan_id,county)) filter(basket_unit and not prior and local_services=0) first_service
            from offerings group by all order by 1,2,3""")
        rows = [
            dict(zip([col[0] for col in result.description], r))
            for r in result.fetchall()
        ]
        q(
            "copy (from offerings order by state,county,plan_id,code) to ? (compression zstd)",
            [str(out / "offerings.parquet")],
        )
        q(
            """copy (select u.*,x.network as route,x.scope from units u
           left join mappings x using(state,sha) order by code,route,county) to ? (compression zstd)""",
            [str(out / "facilities.parquet")],
        )
        summary = {
            "markets": rows,
            "files": {f.name: hashfile(f) for f in out.glob("*.parquet")},
        }
        (out / "audit.json").write_text(json.dumps(summary, indent=2))
        print(out)
        print(
            q(
                "select count(distinct state),count(distinct plan_id),count(distinct (state,plan_id,county)),count(*),countif(basket_unit and not prior),count(distinct (state,plan_id,county)) filter(basket_unit and not prior and local_services=0) from offerings"
            ).fetchall()
        )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
