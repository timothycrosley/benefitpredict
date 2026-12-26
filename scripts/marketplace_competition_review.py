"""Reconcile the three remaining direct and inferred panels with the private checkpoint."""

import sqlite3
from contextlib import closing
from pathlib import Path

import duckdb

from scripts import marketplace_in_competing as indiana
from scripts import marketplace_nd_competing as dakota
from scripts import marketplace_nh_competing as hampshire
from scripts.marketplace_coordination import SHARED
from scripts.marketplace_discovery import DEST, REVIEW
from scripts.marketplace_oscar_choices import PIN
from scripts.marketplace_resume import checkpoint
from scripts.marketplace_review_receipt import append
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


def reconcile(db, sources):
    participation = Path(sources["participation"])
    require(
        hashfile(participation / "manifest.json") == PIN
        and Path(sources["nd_office"]) == dakota.FOLDER,
        "Different participation cohort",
    )
    totals = {}
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        for state in ("IN", "NH", "ND"):
            product = state == "ND"
            if product:
                path = dakota.FOLDER / "prices.parquet"
                table = "product_unit"
                sql = """select county,plan_id,network,code,basis,digest,count(*),min(updated)::varchar,min(checked)::varchar
                       from read_parquet(?) where state_code='ND' and plan_year=2027 group by all order by all"""
                extra = ""
            else:
                path = participation / state / "participation.parquet"
                table = "verified_unit"
                sql = """select county,plan_id,network,code,billing_class,basis,source_sha,count(*),min(snapshot)::varchar,min(directory_date)::varchar
                       from read_parquet(?) where disclosure_level='plan' and year=2027 group by all order by all"""
                extra = "billing_class,"
                require(
                    hashfile(path)
                    == (
                        hampshire.PINS[0]
                        if state == "NH"
                        else indiana.PINS[indiana.PART]
                    ),
                    "Changed direct source",
                )
            rows = d.execute(sql, [str(path)]).fetchall()
            current = sorted(
                db.execute(
                    f"select county,plan,network,code,{extra}basis,sha,price_links,snapshot,directory_date from {table} where state=?",
                    (state,),
                )
            )
            require(rows == current and rows, "Changed unit keys " + state)
            totals[state] = {
                "evidence_sha": hashfile(path),
                "scope": "inferred product" if product else "direct",
                "units": len({(r[0], r[1], r[3]) for r in rows}),
                "links": sum(r[-3] for r in rows),
            }
    return totals


def build():
    require(REVIEW, "Private checkpoint required")
    cache = ROOT / "reports/national-discovery/competing-IN-63k0c9x3/projection.json.gz"
    with (
        reservation(4_000_000),
        closing(
            sqlite3.connect((DEST / "inventory.sqlite").as_uri() + "?mode=ro", uri=True)
        ) as db,
    ):
        db.execute("begin")
        progress, sources = checkpoint(db, DEST)
        counts = reconcile(db, sources)
        nh = hampshire.run()
        nd = dakota.audit()
        ind = indiana.review(cached=cache)
        require(
            not nh["held"]
            and not nh["collapsed"][0][0]
            and not ind["rejected_links"]
            and not nd["same_npi"]["links"]
            and not nd["same_role_city_zip"]["links"]
            and not nd["displayed_conflicts"],
            "Recheck disputed amounts",
        )
        return append(
            data_directory(SHARED / "integration/competition"),
            REVIEW,
            {
                "checkpoint": progress["generated_at"],
                "score_sha": hashfile(DEST / "integration/scorecard.json"),
                "scope": "Repeat validation only. Zero additional coverage. Different clinicians or billers can have different terms. No ownership or patient cost claim.",
                "counts": counts,
                "NH": nh,
                "IN": ind,
                "ND": nd,
            },
        )


if __name__ == "__main__":
    print(build())
