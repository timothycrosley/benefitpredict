"""Offline Washington individual exchange premium parity against OIC filings."""

import csv
import io
import json
import subprocess
import sys
import tempfile
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import duckdb

from benefitpredict.regions.wa.state_filings import COUNTIES, OIC_PAGE, parse_schedule
from scripts import audit_wa_counties as audit
from scripts.marketplace_kentucky import unique
from scripts.marketplace_newmexico import AGES
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

REVIEW = "865dd8141562149887b025d6af8e52f673a5c8204564ab24e3dcc6d883befc9b"
GAZETTEER = "2025_Gaz_counties_national.zip"
GAZ_SHA = "4c90d0f805779923b5958ab13d0c1e9b99fe4932b786bfcf75dd739bb2dcb4ea"


def geography():
    gaz = ROOT / "raw/parity20" / GAZETTEER
    require(hashfile(gaz) == GAZ_SHA, "WA Census source changed")
    with ZipFile(gaz) as z, z.open(GAZETTEER.replace(".zip", ".txt")) as f:
        counties = {
            r["NAME"].removesuffix(" County"): r["GEOID"]
            for r in csv.DictReader(io.TextIOWrapper(f), delimiter="|")
            if r["USPS"] == "WA"
        }
    require(counties.keys() == COUNTIES.keys() and len(counties) == 39, "WA counties")
    return counties


def parity(raw, book):
    # The comparison pages abbreviate product titles and omit source links.
    by_id = unique(book, lambda p: p["id"])
    require(by_id.keys() == unique(raw, lambda p: p["id"]).keys(), "WA offering set")
    for p in raw:
        require(
            all(
                p[k] == by_id[p["id"]][k]
                for k in ("carrier", "metal", "standard", "premiums")
            ),
            "WA comparison mismatch",
        )


def amounts(premiums):
    cents = [Decimal(str(v)) * 100 for v in premiums]
    require(
        len(cents) == 51 and all(v > 0 and v == int(v) for v in cents),
        "WA age premiums",
    )
    return list(map(int, cents))


def rates(stage, pdfs):
    report = stage / "data/review.json"
    snapshot = stage / "data/filings.json"
    require(hashfile(report) == REVIEW, "WA independent audit drift")
    review = json.loads(report.read_bytes())
    require(
        hashfile(snapshot) == review["filingsSha256"], "WA statewide schedule drift"
    )
    filings = json.loads(snapshot.read_bytes())
    require(
        filings["year"] == review["year"] == 2027
        and filings["source"] == OIC_PAGE
        and filings["counties"].keys() == review["counties"].keys() == COUNTIES.keys(),
        "WA source scope",
    )
    rebuilt = defaultdict(list)
    labels = {}
    digests = review["documentsSha256"]
    for label, (issuer, carrier, filename) in audit.ISSUERS.items():
        url = audit.ROOT + filename
        pdf = pdfs / filename.replace("%20", "_")
        require(hashfile(pdf) == digests[url], "WA PDF changed")
        text = subprocess.check_output(
            ["pdftotext", "-layout", str(pdf), "-"], text=True
        )
        # This parser rejects any age with distinct smoker and non-smoker prices.
        for name, plans in parse_schedule(text, url).items():
            require(
                all(
                    p["id"].startswith(issuer) and p["carrier"] == carrier
                    for p in plans
                ),
                "WA issuer mismatch",
            )
            rebuilt[name].extend(plans)
        labels[carrier] = label
    require(rebuilt.keys() == COUNTIES.keys(), "WA PDF coverage")
    data, rows = {}, []
    for name, c in geography().items():
        area = str(COUNTIES[name])
        source = filings["counties"][name]
        result = review["counties"][name]
        require(
            sorted(rebuilt[name], key=lambda r: r["id"]) == source
            and not result["issues"]
            and result["plans"] == len(source)
            and result["carriers"] == len({p["carrier"] for p in source}),
            "WA OIC filing or audit mismatch",
        )
        book = stage / name.lower().replace(" ", "-") / "data/plans.json"
        parity(source, json.loads(book.read_bytes())["2027"]["plans"])
        payload = []
        data[c] = [name + " County", area, payload]
        for p in source:
            pid = p["id"]
            cents = amounts(p["premiums"])
            carrier = labels[p["carrier"]]
            url = p["source"]
            payload.append(
                [pid, p["name"], carrier, p["metal"], area, cents, cents, None, url]
            )
            rows.append(
                {
                    "state": "WA",
                    "year": 2027,
                    "county": c,
                    "county_name": name + " County",
                    "area": area,
                    "plan_id": pid,
                    "carrier": carrier,
                    "name": p["name"],
                    "metal": p["metal"],
                    "source_url": url,
                    "source_sha": digests[url],
                    "amounts": cents,
                    "standardized_design": p["standard"],
                    "catastrophic_restrictions": p["metal"] == "Catastrophic",
                }
            )
    require(
        len(rows) == 1194
        and len({r["plan_id"] for r in rows}) == 81
        and sum(r["catastrophic_restrictions"] for r in rows) == 17,
        "WA plan inventory",
    )
    return data, rows, review


def browser(data):
    html = Path(__file__).with_name("marketplace_individual.html").read_text()
    for old, new in [
        (
            "New Mexico Office of Superintendent of Insurance 2027 workbook",
            "Washington Office of the Insurance Commissioner 2027 individual rate schedules",
        ),
        ("New Mexico", "Washington"),
        (
            "Check ZIP eligibility, plan requirements and benefit variants with the exchange.",
            "Only on-exchange offerings are included. Catastrophic plans have separate eligibility requirements. Confirm residence and benefit eligibility with the exchange.",
        ),
        ("rating area and source column", "rating area and filed rate schedule"),
        (" · Rate pages ", " · Rating area "),
        (
            "carrier+' · '+level",
            "carrier+' · '+level+(level==='Catastrophic'?' · Restricted eligibility':'')",
        ),
        (
            "PLAN_DATA",
            json.dumps([data, {}, AGES, OIC_PAGE], separators=(",", ":")).replace(
                "<", r"\u003c"
            ),
        ),
    ]:
        require(old in html, "WA template drift")
        html = html.replace(old, new)
    return html


def build(stage, pdfs):
    data, rows, review = rates(stage, pdfs)
    html = browser(data)
    with (
        reservation(50_000_000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="wa-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "WA") / "individual.parquet"
        db.execute(
            """copy (select * exclude(amounts),null::varchar standard_terms,unnest(?) age_band,
          unnest(amounts) monthly_cents,unnest(amounts) tobacco_monthly_cents
          from (select rec.* from unnest(?) t(rec))) to ? (compression zstd)""",
            [AGES, rows, str(dest)],
        )
        require(
            db.execute(
                """select count(*),count(distinct(county,plan_id,age_band)),
          countif(monthly_cents=tobacco_monthly_cents) from read_parquet(?)""",
                [str(dest)],
            ).fetchone()
            == (60894,) * 3,
            "WA output coverage",
        )
        page = out / "index.html"
        page.write_text(html)
        meta = {
            "private": True,
            "source": OIC_PAGE,
            "review": REVIEW,
            "checked": review["checked"],
            "source_sha": review["filingsSha256"],
            "county_control": GAZ_SHA,
            "documents": review["documentsSha256"],
            "scope": "2027 individual exchange gross monthly premiums. County eligibility from each plan's availability rows. No ZIP or individual eligibility inference. Prior matrix audit plus replay of all 12 issuer PDFs against the statewide schedule and county comparisons. No estimated benefits imported.",
            "tobacco_available": True,
            "tobacco_identical": True,
            "catastrophic_restricted_offerings": 17,
            "plans": 81,
            "offerings": 1194,
            "age_cells": 60894,
            "individual": {"WA": hashfile(dest)},
            "web": hashfile(page),
        }
        (out / "manifest.json").write_text(json.dumps(meta, indent=2))
        print(out)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
