"""Reconcile the eight reported CT age-21 cells without promoting modeled prices."""

import json
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.marketplace_connecticut import (
    AREAS,
    REPORT_SHA,
    STANDARDS,
    STANDARDS_SHA,
    URR_SHA,
)
from scripts.marketplace_extensions import validate_files
from scripts.marketplace_kentucky import model, urr
from scripts.national_release import hashfile
from scripts.national_verify import require

PIN = "72e989e8bf6148b5a79e8055c383aeb1302fccb6fca50923e292372c0c582383"
GEO = Path("site/us/data/CT.json")
PID = "76962CT0010005"
CURVE = "https://www.cms.gov/cciio/resources/regulations-and-guidance/downloads/final-guidance-regarding-age-curves-and-state-reporting-12-16-16.pdf#page=4"


def bands(plans, area, official):
    results = {}
    for metal in ("Gold", "Silver", "Bronze"):
        # The age-45 report displays county extremes rounded to whole dollars.
        values = [
            model(p, area, Decimal("1.444"))
            for p in plans.values()
            if p["metal"] in (metal, "Expanded " + metal)
        ]
        low, high = official[metal]
        results[metal] = [
            low,
            high,
            (min(values) + 50) // 100 - low,
            (max(values) + 50) // 100 - high,
        ]
    return results


def apply(db, folder):
    if folder is None:
        saved = db.execute(
            "select version from imported where name='ct_benchmark'"
        ).fetchone()
        if not saved:
            return
        folder = saved[0]
    path = Path(folder)
    require(
        hashfile(path / "metadata.json") == PIN
        and hashfile(STANDARDS) == STANDARDS_SHA
        and hashfile(GEO)
        == "3cb3615e68954f077bead289254943dee48bdec661025b54926ed077e7e99d44",
        "CT benchmark inputs changed",
    )
    require(
        db.execute("select version from imported where name='market_ct'").fetchone()
        == (str(path),),
        "Different CT coverage source",
    )
    validate_files(path, json.loads((path / "metadata.json").read_bytes())["files"])
    with duckdb.connect(config={"threads": 1}) as d:
        direct = d.execute(
            """select county,monthly_cents from read_parquet(?) where state='CT' and year=2027 and plan_id=? and page=52 and source_sha=? and age=21""",
            [str(path / "benchmark.parquet"), PID, REPORT_SHA],
        ).fetchall()
    require(
        len(direct) == 8 and dict(direct) == {c: v[1] for c, v in AREAS.items()},
        "Unreviewed CT benchmark",
    )
    plans = urr("CT", 2027)
    geography = json.loads(GEO.read_bytes())
    standards = json.loads(STANDARDS.read_bytes())["counties"]
    expected = {(pid, c) for pid in plans for c in AREAS}
    actual = set(db.execute("select plan,county from official_supply where state='CT'"))
    require(
        len(expected) == 176
        and actual == expected
        and plans[PID]["name"] == "Choice Silver Standard POS",
        "CT plan roster",
    )
    rows = []
    discrepancy = []
    for county, cents in direct:
        record = db.execute(
            "select monthly_cents,detail from issuer_rate where plan=? and county=? and age=21",
            (PID, county),
        ).fetchone()
        require(record and record[0] == cents, "Missing or altered exchange amount")
        proof = json.loads(record[1])
        require(
            proof["source_sha"] == REPORT_SHA
            and proof["page"] == 52
            and proof["plan_id"] == PID
            and proof["county"] == county
            and proof["age"] == 21
            and proof["monthly_cents"] == cents,
            "CT provenance drift",
        )
        area = geography[county][1]
        silver = sorted(
            (model(p, area), pid) for pid, p in plans.items() if p["metal"] == "Silver"
        )
        require(len(silver) == 2 and silver[1][1] == PID, "CT benchmark identity")
        change = silver[1][0] - cents
        require(change == int(county in {"09007", "09009"}), "Age-21 diagnostic drift")
        checks = bands(plans, area, standards[county]["ranges"])
        discrepancy.extend(
            (county, m, i, v)
            for m, values in checks.items()
            for i, v in enumerate(values[2:])
            if v
        )
        evidence = {
            "report_manifest_sha": REPORT_SHA,
            "source_page": 52,
            "urr_sha": URR_SHA,
            "serff": plans[PID]["serff"],
            "range_page": 38,
            "age45_default_curve": CURVE,
            "age45_official_low_high_and_modeled_deltas_dollars": checks,
            "scope": "Single age only. Filing and range differences are diagnostics.",
        }
        rows.append((PID, county, 21, cents, change, json.dumps(evidence)))
    require(discrepancy == [("09001", "Gold", 0, -1)], "Age-45 diagnostic drift")
    with db:
        db.execute(
            "create table if not exists ct_benchmark_comparison(plan,county,age,reported_cents,modeled_minus_reported_cents,detail,primary key(plan,county,age))"
        )
        db.execute("delete from ct_benchmark_comparison")
        db.executemany("insert into ct_benchmark_comparison values(?,?,?,?,?,?)", rows)
        db.execute("replace into imported values('ct_benchmark',?)", (str(path),))
