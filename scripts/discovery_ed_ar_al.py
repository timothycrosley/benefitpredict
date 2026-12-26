"""Local aggregate Alabama and Arkansas professional emergency screen."""

import json
import os
from pathlib import Path

import duckdb

from scripts.discovery_centene_geography import CONFIG, DIRECTORY, REG
from scripts.discovery_ed_registry import summary
from scripts.discovery_ed_streets import review
from scripts.discovery_rates import require

SOURCES = {
    "AR": (
        "ambetter-ar-6spdwd53",
        "b0c56da7cf40ebc0b7397b8c09d80623c20fd3f6f8de6d04b2752d012a4b2a24",
        "99a3f114ec4129a89dadac69a720db84e0cb961ec7e76608c1df8fce5edbf455",
        "Exchange AR",
    ),
    "AL": (
        "ambetter-al-20grqlhh",
        "d8e474ea3a58e0e028059744359f4217dddc0719442e2fc033859e89c1efe776",
        "f5c3c99b1b7b187da319ac4efb05e813ccc390f41c55a5118573287f731cadde",
        "Exchange AL",
    ),
}


def main():
    os.umask(0o077)
    with duckdb.connect(config=CONFIG) as db:
        for i, state in enumerate(
            review(db, DIRECTORY / "addresses.parquet", subset=SOURCES)
        ):
            db.execute(
                "insert into candidates from clean"
                if i
                else "create temp table candidates as from clean"
            )
        require(REG.stat().st_size == 99964299, "Registry size")
        db.execute(
            """create temp table registry as select npi,kind,state,county,postal,city,tax from read_parquet(?) semi join candidates using(npi) where state='AR'
        union all select npi,kind,state,county,postal,city,tax from read_parquet(?) semi join candidates using(npi) where state='AL'""",
            [str(REG), str(REG)],
        )
        stats = summary(db)
        print(json.dumps(stats))
        print(
            db.execute(
                """select state,billing_code,count(distinct npi),count(distinct provider_group_id),count(distinct (plan_id,county)) from reviewed where emergency and locality and versions=1 and (same_county or missing_county) group by all order by 1,2"""
            ).fetchall()
        )
        if stats["emergency_family"]:
            p = Path("build/discovery-va-consumer/ar-al-professional.parquet")
            require(not p.exists(), "Private projection already exists")
            db.execute(
                "copy (from reviewed where family order by all) to ? (format parquet)",
                [str(p)],
            )


if __name__ == "__main__":
    main()
