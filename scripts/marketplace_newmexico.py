"""Private Presbyterian 2027 issuer county schedules matched to exchange SBCs."""

import csv
import hashlib
import json
import re
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.marketplace_illinois import digest, pdf
from scripts.marketplace_kentucky import FILINGS, RAW, SOURCE, model, unique, urr
from scripts.national_presbyterian import (
    OTHER_COLUMNS,
    PRODUCTS,
    RATE_ID,
    URL,
    parse_rates,
)
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CACHE = ROOT / "raw/national-coverage/nm2027"
STANDARD = Path("site/us/standards/NM2027.json")
COUNTIES = Path("site/us/data/NM.json")
CURVE = Path("site/us/premiums/NM2027.json")
PINS = Path("scripts/national_presbyterian_sources.json")
RATE_SHA = "f07d48c6b9105fb9d469f73eaf548012c7de8839c249097884b519dc450a2cbc"
AGES = ["0-14", *map(str, range(15, 64)), "64+"]
LIMITED = {0, 1, 5, 8}


def source_column(page, col):
    """One-based premium column, excluding the age label."""
    return (OTHER_COLUMNS.index(col) if page == 2 else col) + 1


def source(url, sha):
    require(
        url.startswith(URL) and re.fullmatch(r"\d{5}", url.removeprefix(URL)),
        "Unexpected source",
    )
    path = RAW / ("sbc-" + hashlib.sha256(url.encode()).hexdigest()[:16])
    if not path.is_file() or digest(path) != sha:
        path = CACHE / (url[-5:] + ".pdf")
    require(digest(path) == sha, "Review changed Presbyterian document")
    return pdf(path)


def check_sbc(p, text):
    first = text.split("\f")[0]
    require(
        re.findall(r"57173NM\d{7}-\d\d", first) == [p["id"]]
        and "01/01/2027 - 12/31/2027" in first
        and re.search(r"On[- ]\s*Exchange", first),
        "Exchange SBC identity",
    )
    if p["variant"] == "Base":
        require(
            p["id"].endswith("-01")
            and ("Limited Service Area" in first) == (p["column"] in LIMITED),
            "Base scope",
        )
    costs = first.split("Important Questions")[1].split("Premiums,")[0]
    amounts = [int(n.replace(",", "")) for n in re.findall(r"\$\s*([\d,]+)", costs)]
    require(amounts == p["family"]["ded"][0] + p["family"]["max"][0], "SBC limits")


def check_band(plan, area, values, curve):
    require(
        len(values) == len(curve) == 51
        and min(values) > 0
        and values == sorted(values),
        "Invalid age band",
    )
    errors = [
        model(plan, area, Decimal(factor) / 1000) - cents
        for factor, cents in zip(curve, values, strict=True)
    ]
    require(max(map(abs, errors)) <= 2, "Recheck issuer column against CMS ID")
    return errors


def build():
    require(
        digest(STANDARD)
        == "5c83cae8a9079f37f4427242a1b3a8ca3e3ebe58749d37da07fe16284b48b445",
        "Review New Mexico benefits",
    )
    pins = json.loads(PINS.read_bytes())
    data = json.loads(STANDARD.read_bytes())["presbyterian"]
    require(
        data["source"] == URL + RATE_ID and pins["rates"] == RATE_SHA, "Rate source"
    )
    bands = parse_rates(source(data["source"], RATE_SHA))
    require(json.loads(json.dumps(bands)) == data["bands"], "Published rate mismatch")
    index = json.loads(COUNTIES.read_bytes())
    curve = json.loads(CURVE.read_bytes())["curve"]
    require(
        len(index) == 33 and index.keys() == data["areas"].keys(), "County coverage"
    )
    cms = urr("NM", 2027)
    with FILINGS.open() as f:
        catalog = unique(
            (
                r
                for r in csv.DictReader(f)
                if r["state"] == "NM"
                and r["year"] == "2027"
                and r["hios_id"].startswith("57173NM")
            ),
            lambda r: r["hios_id"],
        )
    sources = dict([SOURCE[RAW / "urr2027.zip"], (data["source"], RATE_SHA)])
    variants = unique(data["plans"], lambda p: p["id"])
    bases = unique(
        (r for r in variants.values() if r["variant"] == "Base"), lambda p: p["id"][:-3]
    )
    require(
        len(variants) == 21
        and len(bases) == 8
        and catalog.keys()
        == bases.keys()
        == {pid for pid in cms if pid.startswith("57173NM")},
        "Plan scope",
    )
    for p in variants.values():
        product, docs = PRODUCTS[p["column"]]
        url = p["source"]
        require(
            p["name"] == "Presbyterian " + product
            and url in {URL + str(n) for n in docs}
            and p["column"] == bases[p["id"][:-3]]["column"],
            "Rate sheet mapping",
        )
        sources[url] = pins[url[-5:]]
        check_sbc(p, source(url, sources[url]))
    rows = []
    for pid, p in sorted(bases.items()):
        col = p["column"]
        plan = cms[pid]
        filing = catalog[pid]
        require(
            plan["submission"] == filing["submission"]
            and plan["metal"] == filing["metal"]
            and plan["metal"] in p["name"]
            and ("Limited Service Area" in plan["name"]) == (col in LIMITED),
            "CMS identity",
        )
        for county, (name, area, *_) in sorted(index.items()):
            page = {"1": 0, "4": 1, "2": 2, "3": 2, "5": 2}[area]
            require(
                page == data["areas"][county]
                and ((col in bands[page]) == (col not in LIMITED or page != 2)),
                "Service area drift",
            )
            if col not in bands[page]:
                continue
            values = bands[page][col]
            errors = check_band(plan, area, values, curve)
            rows.append(
                (
                    county,
                    name,
                    pid,
                    p["name"],
                    plan["metal"],
                    plan["name"],
                    plan["submission"],
                    area,
                    page + 1,
                    source_column(page, col),
                    p["source"],
                    sources[p["source"]],
                    values,
                    errors,
                )
            )
    require(
        Counter(r[2] for r in rows)
        == {pid: 5 if p["column"] in LIMITED else 33 for pid, p in bases.items()},
        "County totals",
    )
    return rows, list(variants.values()), sources


def write(db, out, rows):
    db.execute(
        """create table schedules(county varchar, county_name varchar, plan_id varchar, name varchar, metal varchar, filing_name varchar, submission varchar, area varchar, source_page integer, source_column integer, sbc varchar, sbc_sha varchar, amounts integer[], errors integer[], primary key(county,plan_id))"""
    )
    db.executemany("insert into schedules values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    db.execute(
        """copy (select 'NM' as state, 2027 as year, * exclude(amounts,errors),
 'Presbyterian Health Plan, Inc.' as carrier, null::varchar as network_name,
 null::varchar as network, null::varchar as evidence, true as benefits,
 true as premium_ready, 'unverified' as zip_restrictions, ? as source_sha
 from schedules order by county,plan_id) to ? (format parquet,compression zstd)""",
        [RATE_SHA, str(out / "plans.parquet")],
    )
    db.execute(
        """copy (select county, plan_id,area,source_page,source_column,unnest(?) as age_band, unnest(amounts) as monthly_cents, unnest(errors) as cms_minus_issuer_cents
 from schedules order by county,plan_id,age_band) to ? (format parquet,compression zstd)""",
        [AGES, str(out / "rates.parquet")],
    )
    summary = db.execute(
        """select count(*), count(distinct (county,plan_id,age_band)),count(distinct (source_page,source_column,age_band)),max(abs(cms_minus_issuer_cents)), countif(cms_minus_issuer_cents=0)
 from read_parquet(?)""",
        [str(out / "rates.parquet")],
    ).fetchone()
    require(summary[:4] == (7752, 7752, 1020, 2), "Rate validation")
    return summary[-1]


def run():
    rows, variants, sources = build()
    with (
        reservation(15000000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="nm2027-", dir=data_directory(root / "staging/national-coverage")
            )
        )
        exact = write(db, out, rows)
        (out / "benefits.json").write_text(
            json.dumps(variants, sort_keys=True, indent=2) + "\n"
        )
        summary = {
            "plans": 8,
            "counties": 33,
            "offerings": len(rows),
            "variants": len(variants),
            "monthly_age_rates": len(rows) * 51,
            "exact_cms_diagnostics": exact,
            "unique_published_cells": 1020,
        }
        report = {
            "summary": summary,
            "private": True,
            "source_urls": sources,
            "inputs": {
                str(k): digest(k) for k in (STANDARD, COUNTIES, CURVE, FILINGS, PINS)
            },
            "files": {p.name: digest(p) for p in out.iterdir()},
            "retrievals": [
                json.loads(line)
                for line in (CACHE / "attempts.jsonl").read_text().splitlines()
            ],
            "scope": "Presbyterian 2027 issuer monthly gross age rates in USD cents. ZIP and variant eligibility unverified. Filing models are diagnostic only. No provider or network assignment.",
        }
        (out / "metadata.json").write_text(
            json.dumps(report, sort_keys=True, indent=2) + "\n"
        )
        print(out, summary)


if __name__ == "__main__":
    run()
