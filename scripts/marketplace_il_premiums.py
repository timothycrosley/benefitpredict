"""Illinois report minima with unique plan candidates. Keep identity inferred."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts import national_illinois as report
from scripts.marketplace_il_areas import PIN
from scripts.marketplace_illinois import pdf
from scripts.marketplace_illinois_areas import COUNTIES, PRIOR, STATE
from scripts.national_premiums import normalize
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PID = "54322IL0090010"
CATALOG = "a19ab05ca005b379b81fc72f59fe11d4f51d83e6a269e2363a1a815fcffd1356"
GEOGRAPHY = ROOT / "staging/national-coverage/il-issuer-areas-_sph55x2/review.json"
EXPECTED = {"17007": 49879, "17111": 46460, "17177": 49879, "17201": 49879}
SOURCE = report.SOURCE + "#page=20"
SCOPE = "Illinois reports the lowest Gold premium for a 21-year-old non-smoker before subsidies. The plan ID is inferred because MercyCare offers one exchange Gold plan. Check eligibility and the exact price with Get Covered Illinois. No other ages or tobacco quotes are available."
ISSUER = {
    "11574": "Oscar",
    "27833": "Celtic",
    "36096": "HCSC",
    "42529": "United",
    "54322": "MercyCare",
}


def candidates(pairs, catalog):
    options = {}
    for r in pairs:
        key = r["county"], ISSUER[r["issuer"]], catalog[r["hios_id"]]["metal"]
        options.setdefault(key, []).append(r)
    return {k: v[0] for k, v in options.items() if len(v) == 1}


def controls():
    path = STATE / "analysis.pdf"
    require(
        hashfile(path) == report.DIGEST
        and hashfile(GEOGRAPHY) == PIN
        and hashfile(PRIOR / "catalog.json") == CATALOG,
        "Illinois inputs changed",
    )
    catalog = json.loads((PRIOR / "catalog.json").read_bytes())
    pairs = json.loads(GEOGRAPHY.read_bytes())["pairs"]
    require(
        len(catalog) == 263
        and len(pairs) == 2270
        and {r["hios_id"] for r in pairs} == catalog.keys(),
        "Incomplete Illinois controls",
    )
    require(
        [
            pid
            for pid, r in catalog.items()
            if pid.startswith("54322") and r["metal"] == "Gold"
        ]
        == [PID],
        "MercyCare Gold identity",
    )
    geo = json.loads(COUNTIES.read_bytes())
    names = {normalize(r[0]): c for c, r in geo.items()}
    regions = {c: r[1] for c, r in geo.items()}
    pages = pdf(path).split("\f")
    unique = candidates(pairs, catalog)
    rows = []
    for page, metal in [(14, "Bronze"), (16, "Silver"), (20, "Gold")]:
        tab = report.table(
            pages[page - 1],
            report.BRONZE if page == 14 else report.OTHERS,
            names,
            regions,
        )
        require(len(tab) == 102, "Incomplete county minima")
        for c, (price, issuer) in sorted(tab.items()):
            r = unique.get((c, issuer, metal))
            if r is None:
                continue
            require(
                page == 20
                and issuer == "MercyCare"
                and r["hios_id"] == PID
                and r["name"] == r["rbis_name"] == catalog[PID]["name"]
                and r["serff"] == "MCIN-134909414"
                and r["all_candidates_agree"]
                and r["rating_area"] == regions[c]
                and price == r["initial_age21_cents"],
                "Review changed minimum",
            )
            rows.append(
                {
                    "state": "IL",
                    "year": 2027,
                    "plan_id": PID,
                    "county": c,
                    "county_name": geo[c][0],
                    "area": regions[c],
                    "carrier": catalog[PID]["company"],
                    "issuer": r["issuer"],
                    "metal": metal,
                    "name": r["name"],
                    "submission": r["filing"],
                    "serff": r["serff"],
                    "age": 21,
                    "age_band": "21",
                    "monthly_cents": price,
                    "source_sha": report.DIGEST,
                    "source_url": SOURCE,
                    "page": page,
                    "benchmark_only": True,
                    "identity_inferred": True,
                    "limitations": SCOPE,
                }
            )
    require(
        len(rows) == 4 and {r["county"]: r["monthly_cents"] for r in rows} == EXPECTED,
        "Illinois examples changed",
    )
    return rows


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
                    "Gold",
                    "20",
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
            "Illinois Department of Insurance, page 20",
        ),
        ("New Mexico individual premiums", "Illinois Gold minimum at age 21"),
        ("New Mexico · Individual premiums", "Illinois · Inferred plan"),
        (
            "Compare one person’s gross monthly premium before subsidies. The regulator lists the same amounts for tobacco and non-tobacco use. Check ZIP eligibility, plan requirements and benefit variants with the exchange.",
            SCOPE,
        ),
        ("Age band", "Reported age"),
        ("age.value='40'", "age.value='21';age.disabled=true"),
        (
            "plans.length+' plans · Rating area '+area+' · Lowest gross premium first'",
            "'Inferred plan · Rating area '+area",
        ),
        ("rating area and source column", "rating area and report page"),
        (" · Rate pages ", " · Report page "),
        ("PLAN_DATA", json.dumps([data, {}, ["21"], SOURCE]).replace("<", r"\u003c")),
    ]:
        require(old in html, "Template drift")
        html = html.replace(old, new)
    return html


def build():
    rows = controls()
    html = browser(rows)
    with (
        reservation(2000000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="il-minimum-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "IL") / "individual.parquet"
        d.execute(
            "copy (select rec.*,null::integer tobacco_monthly_cents,null::varchar standard_terms from unnest(?) t(rec)) to ? (compression zstd)",
            [rows, str(dest)],
        )
        page = out / "index.html"
        page.write_text(html)
        manifest = {
            "private": True,
            "source": SOURCE,
            "source_sha": report.DIGEST,
            "area_review": PIN,
            "catalog": CATALOG,
            "scope": SCOPE,
            "benchmark_only": True,
            "identity_inferred": True,
            "age_bands": ["21"],
            "plans": 1,
            "listings": 4,
            "age_cells": 4,
            "full_schedules": 0,
            "tobacco_available": False,
            "individual": {"IL": hashfile(dest)},
            "web": hashfile(page),
            "held_minima": 302,
        }
        proof = out / "manifest.json"
        proof.write_text(json.dumps(manifest, indent=2))
        print(out, hashfile(proof))


if __name__ == "__main__":
    build()
