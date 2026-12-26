"""Eight AHCT age-21 benchmark observations. Never expand to other ages."""

import json
import re
import subprocess
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_connecticut import AREAS, REPORT, REPORT_SHA
from scripts.marketplace_ct_benchmark import GEO, PID, PIN
from scripts.marketplace_ct_individual import PDF, RATES_DIR, audit
from scripts.marketplace_extensions import validate_files
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

FOLDER = ROOT / "staging/national-coverage/ct2027-jrjao4gp"
SOURCE = REPORT + "#page=52"
GROUPS = [[57, 61], list(range(84, 89)), list(range(90, 95))]
SCOPE = "ConnectiCare Benefits Choice Silver Standard POS only. Age 21 gross monthly benchmark before subsidies. No other ages, household totals or tobacco amounts verified. Check address and eligibility with Access Health CT."


def repeated(pages):
    tables = {}
    for group in GROUPS:
        for n in group:
            body = pages[n - 1]
            cells = []
            for county, _ in AREAS.values():
                row = re.search(r"^\s*" + re.escape(county) + r"\s+(\S.*)$", body, re.MULTILINE)
                require(row is not None, "CT missing example")
                money = re.findall(r"\$[\d,]+(?:\.\d\d)?", row[1])
                require(len(money) >= 2, "CT incomplete example")
                cells.append(money)
            tables[n] = cells
        require(
            all(tables[n] == tables[group[0]] for n in group),
            "Review changed CT household examples",
        )
    return GROUPS


def controls():
    require(hashfile(FOLDER / "metadata.json") == PIN, "CT source package")
    meta = json.loads((FOLDER / "metadata.json").read_bytes())
    validate_files(FOLDER, meta["files"])
    require(
        meta["official_review"]["benchmark"] == SOURCE and hashfile(PDF) == REPORT_SHA,
        "CT primary source",
    )
    cells = audit(RATES_DIR)
    require(
        len(cells) == 176 and sum(r[3] for r in cells) == 4488, "CT opportunity scope"
    )
    observations = {
        c: json.loads(detail)["benchmark_age21_cents"]
        for pid, c, _, _, detail in cells
        if pid == PID
    }
    pages = subprocess.check_output(
        ["pdftotext", "-layout", str(PDF), "-"], text=True
    ).split("\f")
    repeated(pages)
    geo = json.loads(GEO.read_bytes())
    with duckdb.connect(config={"threads": 1}) as db:
        q = db.execute(
            """select b.*,p.county_name,p.name,p.carrier,p.metal,p.issuer,p.submission,
        p.zip_restrictions,p.source_sha filing_sha from read_parquet(?) b join read_parquet(?) p
        using(state,year,county,plan_id) order by county""",
            [str(FOLDER / "benchmark.parquet"), str(FOLDER / "plans.parquet")],
        )
        cols = [col[0] for col in q.description]
        rows = [dict(zip(cols, r, strict=True)) for r in q.fetchall()]
    require(
        len(rows) == 8
        and {r["county"] for r in rows} == observations.keys() == AREAS.keys(),
        "CT county count",
    )
    for r in rows:
        c = r["county"]
        require(
            r["state"] == "CT"
            and r["year"] == 2027
            and r["plan_id"] == PID
            and r["age"] == 21
            and r["source_sha"] == REPORT_SHA
            and r["page"] == 52
            and r["monthly_cents"] == observations[c] == AREAS[c][1]
            and r["name"] == "Choice Silver Standard POS"
            and r["metal"] == "Silver"
            and r["county_name"] == geo[c][0],
            "CT benchmark drift",
        )
        r.update(area=geo[c][1], source_url=SOURCE, age_band="21", benchmark_only=True)
    return rows, meta


def browser(rows):
    html = Path(__file__).with_name("marketplace_individual.html").read_text()
    data = {
        r["county"]: [
            r["county_name"],
            r["area"],
            [
                [
                    PID,
                    r["name"],
                    r["carrier"],
                    r["metal"],
                    "52",
                    [r["monthly_cents"]],
                    None,
                    None,
                    SOURCE,
                ]
            ],
        ]
        for r in rows
    }
    for old, new in [
        (
            "New Mexico Office of Superintendent of Insurance 2027 workbook",
            "Access Health CT 2027 consumer impact report, page 52",
        ),
        ("New Mexico individual premiums", "Connecticut benchmark at age 21"),
        ("New Mexico · Individual premiums", "Connecticut · Age 21 benchmark"),
        (
            "Compare one person’s gross monthly premium before subsidies. The regulator lists the same amounts for tobacco and non-tobacco use. Check ZIP eligibility, plan requirements and benefit variants with the exchange.",
            SCOPE,
        ),
        ("Age band", "Reported age"),
        ("age.value='40'", "age.value='21';age.disabled=true"),
        (
            "plans.length+' plans · Rating area '+area+' · Lowest gross premium first'",
            "'Second-lowest Silver plan · Rating area '+area",
        ),
        ("rating area and source column", "rating area and report page"),
        (" · Rate pages ", " · Report page "),
        (
            "PLAN_DATA",
            json.dumps([data, {}, ["21"], SOURCE], separators=(",", ":")).replace(
                "<", r"\u003c"
            ),
        ),
    ]:
        require(old in html, "CT template scope")
        html = html.replace(old, new)
    return html


def build():
    rows, meta = controls()
    text = browser(rows)
    with (
        reservation(10_000_000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="ct-benchmark-only-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "CT") / "individual.parquet"
        db.execute(
            """copy (select rec.*,null::integer tobacco_monthly_cents,null::varchar standard_terms
          from unnest(?) t(rec)) to ? (compression zstd)""",
            [rows, str(dest)],
        )
        require(
            db.execute(
                """select count(*),count(distinct county),countif(age_band='21' and benchmark_only)
          from read_parquet(?)""",
                [str(dest)],
            ).fetchone()
            == (8, 8, 8),
            "CT output scope",
        )
        page = out / "index.html"
        page.write_text(text)
        m = {
            "private": True,
            "source": SOURCE,
            "source_sha": REPORT_SHA,
            "upstream_manifest": PIN,
            "upstream_metadata": meta,
            "scope": SCOPE,
            "benchmark_only": True,
            "age_bands": ["21"],
            "plans": 1,
            "counties": 8,
            "listings": 8,
            "age_cells": 8,
            "full_schedules": 0,
            "tobacco_available": False,
            "holds": {
                "repeated_household_examples": GROUPS,
                "preliminary_cells": 4488,
                "missing_age_schedules": 88,
                "reason": "Whole-dollar household tables recur for different compositions. No age interpolation or after-subsidy figures.",
                "filing_check": {
                    "date": "2026-12-25",
                    "url": "https://www.catalog.state.ct.us/cid/portalApps/HealthCareFiling2027.aspx",
                    "http_status": None,
                    "detail": "Connection reset by peer (curl 56)",
                    "evidence": "insufficient matching evidence",
                    "serff": ["CCIC-134963418", "AWLP-134968308"],
                },
            },
            "individual": {"CT": hashfile(dest)},
            "web": hashfile(page),
        }
        (out / "manifest.json").write_text(json.dumps(m, indent=2))
        print(out)


if __name__ == "__main__":
    build()
