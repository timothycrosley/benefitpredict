"""Validate comparable Oscar billing IDs against the selected private replay."""

import json
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_choices import credit
from scripts.marketplace_oscar_residual import PIN as PARENT
from scripts.national_release import hashfile
from scripts.national_verify import require

PIN = "1bc148317a812c8abc0d7896eaf41841260de1a5d7667152861900d936721c69"
SUMMARY = "9a6585fce53b0f5ab60a8a1c546b493b3b8cd3ab550c9882d34065fa68b358dd"


def verified(db, source):
    manifest = source / "manifest.json"
    require(hashfile(manifest) == PIN, "Wrong Oscar participation")
    meta = json.loads(manifest.read_bytes())
    review = meta["oscar_residual"]
    path = Path(review["summary"])
    require(
        review["parent"] == PARENT
        and review["sha256"] == SUMMARY
        and hashfile(path) == SUMMARY,
        "Oscar proof changed",
    )
    report = json.loads(path.read_bytes())
    panels = {k: v for k, v in report["panels"].items() if "three" in v}
    require(report["parent"] == PARENT and len(panels) == 8, "Partial Oscar scope")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "500MB", "temp_directory": ""}
    ) as d:
        for state in sorted({k[:2] for k in panels}):
            file = source / state / "participation.parquet"
            require(
                hashfile(file) == meta["states"][state]["sha256"], "Oscar links changed"
            )
            for key, v in panels.items():
                if key[:2] != state:
                    continue
                network, sha = v["network"], v["digest"]
                require(
                    meta["overlap_review"][state + "-" + network]
                    == {"network": network, "withheld_links": v["rejected"][0]},
                    "Wrong Oscar quarantine",
                )
                rows = d.execute(
                    """select plan_id,county,code,count(*) from read_parquet(?)
                  where network=? and state=? and source_sha=? and disclosure_level='product' and year=2027
                  and basis='negotiated' and billing_class='professional' and setting='both'
                  and modifier='' and cents>0 and expiration_date>=date '2027-01-01'
                  group by all order by 1,2,3""",
                    [str(file), network, state, sha],
                ).fetchall()
                actual = db.execute(
                    """select plan,county,code,price_links from product_unit
                  where state=? and network=? and sha=? and basis='negotiated' order by 1,2,3""",
                    [state, network, sha],
                ).fetchall()
                validate(rows, actual, v)
    return panels


def validate(rows, actual, entry):
    require(
        rows == [tuple(row) for row in actual]
        and [sum(r[3] for r in rows), len(rows), len({r[:2] for r in rows})]
        == entry["retained"],
        "Oscar product evidence changed",
    )
    targets = {tuple(r) for r in entry["three"]}
    require(
        len(targets) == len(entry["three"])
        and targets <= {r[:3] for r in rows if r[3] >= 3},
        "Unproven Oscar billing floor",
    )


def apply(db):
    """Run after listing quality refresh. Ownership and service totals are unchanged."""
    if not db.execute(
        "select 1 from sqlite_master where type='table' and name='rate_overlap_hold'"
    ).fetchone():
        return {}
    source = Path(
        db.execute(
            "select version from imported where name='participation'"
        ).fetchone()[0]
    )
    panels = verified(db, source)
    summary = {
        k: {
            "units": r["retained"][1],
            "supported": r["retained"][1],
            "three": r["three"],
        }
        for k, r in panels.items()
    }
    return credit(db, summary, panels)
