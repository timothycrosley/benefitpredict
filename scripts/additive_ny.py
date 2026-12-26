"""Extend the pinned eight-state additive catalog with NY MVP Secure only."""

import csv
import gzip
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import duckdb

from scripts import additive_catalog as cat
from scripts.national_catalog import encode
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_scan import Scan
from scripts.wa_storage import ROOT, data_directory, reservation

PARENT = cat.STAGE / "additive-catalog-76_qz91y"
PIN = "bb0c336cd09669c27fbcb394766bed429a60ba7636cb155c3058c41e243a2498"
NY = cat.STAGE / "ny-individual-kltobpw1"
NY_SHA = "daae54c62d6d53f0e50f0ba06875d3171e03929e63fe3c6e65ca8f07a8b29bf3"
PLAN = "56184NY0220002"
LABELS = (
    "Individual",
    "Couple",
    "Subscriber and one dependent",
    "Subscriber and two dependents",
    "Subscriber and three or more dependents",
    "Couple and one dependent",
    "Couple and two dependents",
    "Couple and three or more dependents",
)
NOTICE = "Catastrophic coverage requires special federal eligibility. Confirm eligibility, address and dependent rules with NY State of Health. These household rates do not establish eligibility for child-only coverage."
CFG = {"threads": 1, "memory_limit": "300MB", "max_temp_directory_size": "0GB"}


def checked(path, sha):
    return json.loads(cat.verified(path, sha).read_bytes())


def records(db, m):
    meta = checked(NY / "manifest.json", NY_SHA)
    audit = checked(NY / "review.json", meta["review"])
    rates = {s["area"]: s for s in audit["schedules"] if s["plan_id"] == PLAN}
    counties = checked(Path(meta["counties"]["path"]), meta["counties"]["sha256"])
    e = meta["new_evidence"]
    docs = {k: meta["sources"][e[k]] for k in ("filing", "exhibit", "rates")}
    for src in docs.values():
        cat.verified(Path(src["path"]), src["sha256"])
    page = subprocess.check_output(
        ["pdftotext", "-f", "37", "-l", "37", "-layout", docs["filing"]["path"], "-"],
        text=True,
    )
    names = {
        v[0]
        .removesuffix(" County")
        .upper()
        .replace("ST. LAWRENCE", "SAINT LAWRENCE"): k
        for k, v in counties.items()
    }
    areas = {
        names[n]: a
        for n, a in re.findall(
            r"^([A-Z ]+?)\s+([1-8]) .+?\s+Yes\s+[\d.]+\s*$", page, re.MULTILINE
        )
    }
    fed = audit["federal_plans"][PLAN]
    require(
        fed["Plan Published Indicator"] == "Yes"
        and fed["Plan Type"] == "HMO"
        and fed["Level of Coverage"] == "Catastrophic"
        and fed["Network ID"] == "NYN001"
        and fed["Service Area ID"] == "NYS001"
        and fed["Market Coverage"] == "Individual"
        and {c for pid, c in audit["federal_counties"] if pid == PLAN} == areas.keys(),
        "Service area mismatch",
    )
    with cat.verified(NY / "new.csv", meta["new"]).open() as f:
        new = [r["county"] for r in csv.DictReader(f) if r["plan_id"] == PLAN]
    bundle = checked(cat.RECEIPTS / "r2/bundle.json", cat.BUNDLE)
    index = checked(
        ROOT / "staging" / bundle["catalog"].removeprefix("releases/"),
        bundle["catalog_sha256"],
    )
    old, fips, proof = cat.baseline(db, "NY", bundle, index)
    prior = {c for c, pid in old if pid == PLAN}
    require(
        len(new) == len(set(new)) == 40
        and len(prior) == 5
        and len(areas) == 45
        and set(new) | prior == areas.keys()
        and areas.keys() <= fips
        and set(areas.values()) == rates.keys(),
        "County reconciliation",
    )
    proof.update(new_plan_ids=0)
    m["baseline"]["NY"] = proof
    web = cat.verified(
        ROOT / "staging" / bundle["states"]["NY"]["catalog"].removeprefix("releases/"),
        proof["catalog_sha256"],
    )
    catalogs = json.loads(gzip.decompress(web.read_bytes()))["catalogs"]
    controls = []
    for c in sorted(prior):
        term = next(p for p in catalogs["NY27/" + c]["plans"] if p["id"] == PLAN)
        require(
            term.pop("rates") == {areas[c]: rates[areas[c]]["eight_cents"]},
            "Control price",
        )
        controls.append(term)
    terms = controls[0]
    require(
        all(p == terms for p in controls)
        and terms["sharedVisits"]
        and terms["freeVisits"] == {"Primary care": 3, "Outpatient mental health": 3}
        and not terms.get("zips")
        and terms["metal"] == "Catastrophic",
        "Variant terms",
    )
    summary = cat.summary(terms, PLAN)
    summary.insert(
        1,
        [
            "Shared visits",
            "Three qualifying visits at no charge across primary care and outpatient mental health combined.",
        ],
    )
    fam = cat.verified(NY / "NY/family.parquet", meta["family"]["NY"])
    valid = db.execute(
        """select county,area,tier,monthly_cents from read_parquet(?) where state='NY' and year=2027 and plan_id=?
        and not federal_area_conflict and not exhibit_rate_conflict and serff='MVPH-134941994'
        and source_sha=?""",
        [str(fam), PLAN, docs["rates"]["sha256"]],
    ).fetchall()
    require(len(valid) == 180 and len(set(valid)) == 180, "Missing premium controls")
    scan = Scan(
        set(json.loads(Path("build/hf-wa/deny.json").read_bytes())) - {"gold", "lab"}
    )
    for county in sorted(new):
        area = areas[county]
        schedule = rates[area]
        prices = schedule["eight_cents"]
        require(
            counties[county][1] == area
            and schedule["source"] == e["rates"]
            and all(type(v) is int and v > 0 for v in prices)
            and len(set(prices[2:5])) == len(set(prices[5:])) == 1
            and all(
                (county, area, k, v) in valid
                for k, v in zip(
                    meta["tiers"], [prices[i] for i in (0, 1, 2, 5)], strict=True
                )
            ),
            "Tier integrity",
        )
        item = {
            "plan_id": PLAN,
            "issuer": "56184",
            "carrier": terms["issuer"],
            "name": fed["Plan Marketing Name"],
            "metal": terms["metal"],
            "availability": "On-exchange HMO. " + NOTICE,
            "zip_status": "Whole county in service area NYS001",
            "source": "NY Department of Financial Services, MVP filing pages 8, 28, 37 and 43 and CMS Plan Finder 2027.",
            "source_sha": docs["filing"]["sha256"],
            "source_url": docs["filing"]["url"] + "#page=37",
            "submission": "MVPH-134941994",
            "formulary": None,
            "benefits": terms,
            "benefit_summary": summary,
            "premium": {
                "area": area,
                "monthly_cents": dict(zip(LABELS, prices, strict=True)),
                "source_sha": docs["rates"]["sha256"],
                "source_url": docs["rates"]["url"],
                "scope": "2027 New York monthly household premiums before savings. "
                + NOTICE,
            },
        }
        scan.walk(item)
        yield county, item


def build(out):
    """Caller holds the SSD reservation."""
    out = data_directory(out)
    require(not any(out.iterdir()), "Need empty destination")
    m = checked(PARENT / "manifest.json", PIN)
    require(
        m["bundle"] == cat.BUNDLE and len(m["states"]) == 8 and "NY" not in m["states"],
        "Wrong parent",
    )
    for key, sha in m["files"].items():
        target = out / key
        data_directory(target.parent)
        shutil.copyfile(cat.verified(PARENT / key, sha), target)
        cat.verified(target, sha)
    m.update(parent_sha256=PIN, ny_review_sha256=NY_SHA)
    data_directory(out / "NY")
    rows = []
    counts = {}
    with duckdb.connect(config=CFG) as d:
        for c, p in records(d, m):
            key = f"NY/{c}.json.gz"
            doc = {"state": "NY", "year": 2027, "county": c, "plans": [p]}
            (out / key).write_bytes(
                gzip.compress(encode(doc), mtime=0, compresslevel=6)
            )
            require(
                json.loads(gzip.decompress((out / key).read_bytes())) == doc,
                "NY web mismatch",
            )
            m["files"][key] = hashfile(out / key)
            counts[c] = {
                "path": key,
                "bytes": (out / key).stat().st_size,
                "sha256": m["files"][key],
                "rows": 1,
            }
            rows.append(
                (
                    "NY",
                    2027,
                    c,
                    PLAN,
                    p["carrier"],
                    p["name"],
                    p["metal"],
                    encode(p).decode(),
                )
            )
        key = "NY/listings.parquet"
        d.execute("""create temp table listings(state varchar,year integer,county varchar,plan_id varchar,
          carrier varchar,name varchar,metal varchar,plan_json varchar)""")
        d.executemany("insert into listings values(?,?,?,?,?,?,?,?)", rows)
        d.execute(
            "copy (from listings order by county) to ? (format parquet,compression zstd)",
            [str(out / key)],
        )
        require(
            len(rows) == 40
            and d.read_parquet(out / key).order("county").fetchall() == rows,
            "NY export mismatch",
        )
        m["files"][key] = hashfile(out / key)
        m["states"]["NY"] = {
            "listings": 40,
            "plans": 1,
            "benefits": 40,
            "premiums": 40,
            "counties": counts,
            "parquet": key,
        }
    (out / "manifest.json").write_bytes(encode(m))
    return m


if __name__ == "__main__":
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(100_000_000):
        path = Path(
            tempfile.mkdtemp(prefix="additive-catalog-", dir=data_directory(cat.STAGE))
        )
        print(path, flush=True)
        report = build(path)
        print(hashfile(path / "manifest.json"), len(report["files"]))
