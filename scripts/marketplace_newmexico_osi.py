"""Private 2027 New Mexico on-exchange county premiums, based on the OSI workbook."""

import json
import re
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.marketplace_illinois import cents, digest
from scripts.marketplace_kentucky import model, unique, urr
from scripts.marketplace_newmexico import AGES, COUNTIES, CURVE, build
from scripts.marketplace_newmexico_bcbs import validate
from scripts.national_verify import require
from scripts.national_workbook import workbook
from scripts.wa_storage import ROOT, data_directory, reservation

CACHE = ROOT / "raw/national-coverage/nm2027-osi"
BOOK_SHA = "c773b2b8e26e85c7bfcc1902df3434d0661f3258529cda6bae63af41acde678e"
BOOK_URL = "https://www.osi.state.nm.us/wp-content/uploads/2026/09/FY27-individual-market-premium-rate-sheets_broker-sheet.xlsx"
SOURCES = {
    "rates.xlsx": (BOOK_URL, BOOK_SHA),
    "index.html": (
        "https://www.osi.state.nm.us/en/insurance-professionals/life-and-health-division/resource-binder/premium-rate-instructions/",
        "01c2492a29be76dd417f0a9c1147e80777f7b2785870bad960f6906f0c19ec15",
    ),
    "gra.html": (
        "https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/nm-gra",
        "8236124b025bffa81f4802c7d8a1dcb6adba8c695eeb952c9a9e5bad8b38eaf9",
    ),
}
CARRIERS = {
    "75605": "Health Care Service Corporation, a Mutual Legal Reserve Company",
    "57173": "Presbyterian Health Plan, Inc.",
    "19722": "Molina Healthcare of New Mexico",
    "65428": "UnitedHealthcare of New Mexico, Inc.",
}


def geography(text, counties):
    rows = re.findall(
        r"<tr><td><p>Rating Area (\d)</p></td><td><p>([^<]+)</p></td><td><p>&nbsp;</p></td></tr>",
        text,
    )
    mapping = {n: a for a, n in rows}
    require(
        len(mapping) == len(rows) == len(counties) == 33, "Review geographic divisions"
    )
    for name, area, *_ in counties.values():
        label = name.removesuffix(" County")
        require(
            mapping[{"Doña Ana": "Dona Ana", "De Baca": "DeBaca"}.get(label, label)]
            == area,
            "Rating area drift",
        )


def identity(r, k, p):
    require(
        r[0][k] == CARRIERS[p["issuer"]]
        and r[1][k] == p["serff"]
        and r[2][k] == ("Expanded Bronze" if p["metal"] == "Bronze" else p["metal"])
        and r[3][k] == "HMO"
        and r[4][k] == p["name"].replace("\\n", "\n")
        and r[5][k] == p["hios_id"]
        and r[6][k] == "On-Exchange",
        "OSI/CMS identity",
    )
    require(r[7][k] == "Non-Tobacco" and r[59][k] == "Tobacco", "Smoking status")


def region(rows, area, plans, curve):
    require(
        len(rows) == 111
        and rows[0]["A"].startswith("Individual Market\nRating Area " + area + "\n")
        and [r["B"] for r in rows[:8]]
        == [
            "Company Name",
            "SERFF Tracking #",
            "Metal Level",
            "Plan Type",
            "Plan Name",
            "Plan ID",
            "Exchange" if area == "2" else "Exchange Plan",
            "Smoke Status",
        ],
        "Region layout",
    )
    for start in (8, 60):
        require(
            [r["B"] for r in rows[start : start + 51]] == [*AGES[:-1], "64 and over"],
            "Age sequence",
        )
    seen = set()
    for col, pid in rows[5].items():
        if col == "B" or rows[6][col] == "Off-Exchange":
            continue
        p = plans[pid]
        identity(rows, col, p)
        require(pid not in seen, "Duplicate column")
        seen.add(pid)
        rates = [cents(r[col]) for r in rows[8:59]]
        tobacco = [cents(r[col]) for r in rows[60:]]
        require(
            rates == sorted(rates) == tobacco,
            "Review rate progression or smoking difference",
        )
        residual = [
            model(p, area, Decimal(f) / 1000) - amount
            for f, amount in zip(curve, rates, strict=True)
        ]
        require(max(map(abs, residual)) <= 3, "Review CMS residual")
        yield {
            "area": area,
            "plan_id": pid,
            "column": col,
            "metal": p["metal"],
            "carrier": rows[0][col],
            "rates": rates,
            "tobacco": tobacco,
            "residual": residual,
        }


def benchmarks(sheet, records):
    require(
        sheet[0]["B"] == "Plan Year 2027"
        and sheet[17]["B"] == "Note: based on On-Exchange plans only.",
        "Benchmark scope",
    )
    values = unique(sheet[2:17], lambda r: (r["B"], r["C"]))
    for area in "12345":
        for age in ("21", "40", "55"):
            ref = values["Rating Area " + area, age]
            alternatives = sorted(
                (r["rates"][AGES.index(age)], r["plan_id"], r["carrier"])
                for r in records
                if r["area"] == area and r["metal"] == "Silver"
            )
            require(
                alternatives[1] == (cents(ref["D"]), ref["E"], ref["F"]),
                "Silver benchmark disagreement",
            )


def reconcile():
    for name, (_, sha) in SOURCES.items():
        require(digest(CACHE / name) == sha, "Review changed public source")
    require(
        BOOK_URL + '">2027 Individual Market Premium Rate sheets'
        in (CACHE / "index.html").read_text(),
        "Workbook provenance",
    )
    counties = json.loads(COUNTIES.read_bytes())
    geography((CACHE / "gra.html").read_text(), counties)
    curve = json.loads(CURVE.read_bytes())["curve"]
    plans = urr("NM", 2027)
    book = CACHE / "rates.xlsx"
    records = [
        r
        for a in "12345"
        for r in region(list(workbook(book, int(a))), a, plans, curve)
    ]
    require(
        len(records) == 128
        and len(plans) == 28
        and plans.keys() == {r["plan_id"] for r in records},
        "Statewide filing scope",
    )
    benchmarks(list(workbook(book, 6)), records)
    phs, terms, sources = build()
    blue, blue_terms, blue_sources, attempts = validate()
    sources.update(blue_sources)
    sources.update(SOURCES.values())
    phs_by_county = unique(phs, lambda r: (r[0], r[2]))
    blues = unique(blue, lambda r: r[0])
    variants = terms + blue_terms
    base = unique(
        (p for p in variants if p["variant"] == "Base"),
        lambda p: p["id"].removesuffix("-01"),
    )
    require(len(base) == 16 and len(variants) == 41, "Variant universe")
    schedules = []
    matched = set()
    for r in records:
        pid = r["plan_id"]
        p = plans[pid]
        sbc = base.get(pid, {}).get("source")
        blue_row = blues.get(pid)
        name = base[pid]["name"] if sbc else p["name"]
        for county, (county_name, area, *_) in sorted(counties.items()):
            if area != r["area"]:
                continue
            if p["issuer"] == "57173":
                key = county, pid
                require(
                    phs_by_county[key][12] == r["rates"],
                    "Presbyterian premium mismatch",
                )
                matched.add(key)
            schedules.append(
                (
                    county,
                    county_name,
                    pid,
                    name,
                    r["carrier"],
                    r["metal"],
                    p["name"],
                    p["submission"],
                    p["serff"],
                    area,
                    r["column"],
                    sbc,
                    sources[sbc] if sbc else None,
                    blue_row[7] if blue_row else None,
                    blue_row[8] if blue_row else None,
                    r["rates"],
                    r["tobacco"],
                    r["residual"],
                )
            )
    require(
        matched == phs_by_county.keys()
        and Counter(row[2][:5] for row in schedules)
        == {"57173": 152, "75605": 264, "65428": 231, "19722": 165},
        "County offering reconciliation",
    )
    return schedules, variants, sources, attempts


def run():
    rows, variants, sources, attempts = reconcile()
    for directory in ("nm2027", "nm2027-osi"):
        attempts.extend(
            json.loads(line)
            for line in (ROOT / "raw/national-coverage" / directory / "attempts.jsonl")
            .read_text()
            .splitlines()
        )
    with (
        reservation(25000000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="nm-osi-", dir=data_directory(root / "staging/national-coverage")
            )
        )
        db.execute(
            """create table schedules(county varchar, county_name varchar, plan_id varchar, name varchar, carrier varchar, metal varchar, filing_name varchar, submission varchar, serff varchar, area varchar, source_column varchar, sbc varchar, sbc_sha varchar, contract varchar, contract_sha varchar, amounts integer[], tobacco integer[], residual integer[], primary key(county,plan_id))"""
        )
        db.executemany(
            "insert into schedules values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows
        )
        db.execute(
            """copy (select 'NM' as state, 2027 as year, * exclude(amounts,tobacco,residual),
  null::varchar as network_name,null::varchar as network,null::varchar as evidence,
  if(metal='Bronze','Expanded Bronze',metal) as osi_metal, sbc is not null as benefits,true as premium_ready,'unverified' as zip_restrictions, ? as source_sha
  from schedules order by county,plan_id) to ? (format parquet,compression zstd)""",
            [BOOK_SHA, str(out / "plans.parquet")],
        )
        db.execute(
            """copy (select county,plan_id,area,source_column,unnest(?) as age_band,unnest(amounts) as monthly_cents,
  unnest(tobacco) as tobacco_monthly_cents,unnest(residual) as cms_minus_osi_cents
  from schedules order by county,plan_id,age_band) to ? (format parquet,compression zstd)""",
            [AGES, str(out / "rates.parquet")],
        )
        check = db.execute(
            """select count(*), count(distinct (county,plan_id,age_band)),count(distinct (area,source_column,age_band)),countif(monthly_cents<>tobacco_monthly_cents),max(abs(cms_minus_osi_cents)) from read_parquet(?)""",
            [str(out / "rates.parquet")],
        ).fetchone()
        require(check == (41412, 41412, 6528, 0, 3), "Rates export")
        (out / "benefits.json").write_text(
            json.dumps(variants, sort_keys=True, indent=2) + "\n"
        )
        summary = {
            "plans": 28,
            "counties": 33,
            "offerings": len(rows),
            "variants": len(variants),
            "benefit_offerings": sum(bool(r[11]) for r in rows),
            "monthly_age_rates": check[0],
            "unique_plan_area_age": check[2],
            "max_cms_residual_cents": check[4],
            "silver_benchmark_checks": 15,
        }
        report = {
            "private": True,
            "summary": summary,
            "source_urls": sources,
            "retrievals": attempts,
            "inputs": {str(f): digest(f) for f in (COUNTIES, CURVE)},
            "files": {p.name: digest(p) for p in out.iterdir()},
            "scope": "OSI 2027 individual on-exchange gross monthly rates in USD cents for the CMS county rating area. ZIP and household eligibility unverified. No provider network links. OSI Exchange Plan column and exact exchange SBCs govern over inconsistent BCBSNM filing titles. URR residuals are diagnostic.",
        }
        (out / "metadata.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n"
        )
        print(out, summary)


if __name__ == "__main__":
    run()
