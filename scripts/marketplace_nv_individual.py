"""Private Nevada online-exchange nonsmoker rates from hash-checked DOI imports."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_kentucky import unique, urr
from scripts.marketplace_newmexico import AGES
from scripts.marketplace_nv_identity import AGES as FEDERAL_AGES
from scripts.marketplace_nv_identity import (
    AREAS,
    EXCEPTIONS,
    PIN,
    PRICES,
    PROOF,
    SITE,
    checked,
    records,
)
from scripts.national_nevada import SOURCE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def schedule(plan, area):
    rates = plan["rates"]
    require(
        set(rates) == {area} and plan["links"]["Nevada rate search"] == SOURCE,
        "NV rating area or source",
    )
    cents = rates[area]
    require(
        len(cents) == 51
        and all(type(v) is int and v > 0 for v in cents)
        and cents == sorted(cents)
        and abs(cents[-1] - 3 * cents[7]) <= 5,
        "NV age schedule",
    )
    return cents


def eligibility(pid, county, area, service):
    match = service.get((county, pid))
    if match is None:
        require(pid[:5] in {"41094", "43314"}, "Missing federal service area")
        return "DOI only"
    require(
        match["rating_area"] == area
        and match["year"] == "2027"
        and match["issuer"] == pid[:5]
        and match["partial"] == "0"
        and not match["zips"],
        "NV area scope",
    )
    return "DOI and RBIS"


def rates(folder):
    changes = unique(checked(folder), lambda r: (r["county"], r["prior_id"]))
    hashes = json.loads(EXCEPTIONS.read_bytes())["hashes"]
    service = unique(
        (r for r in records(AREAS / "offerings.csv") if r["state"] == "NV"),
        lambda r: (r["county"], r["hios_id"]),
    )
    prices = unique(
        (r for r in records(PRICES) if r["state"] == "NV"),
        lambda r: (r["hios_id"], r["area"], r["age_band"]),
    )
    filings = urr("NV", 2027)
    rows, data, schedules = [], {}, {}
    for county, (name, area, _) in json.loads((SITE / "NV.json").read_bytes()).items():
        path = SITE / "NV27" / (county + ".json")
        digest = hashfile(path)
        require(digest == hashes[path.name], "NV imported DOI schedule changed")
        doc = json.loads(path.read_bytes())
        require(doc["year"] == 2027, "NV plan year")
        payload = []
        data[county] = [name, area, payload]
        for p in doc["plans"]:
            original = p["id"]
            change = changes.pop((county, original), None)
            pid = change["hios_id"] if change else original
            cents = schedule(p, area)
            scope = eligibility(pid, county, area, service)
            # URR is a cross-check on ID and metal only. Its titles are preliminary.
            require(
                filings[pid]["issuer"] == pid[:5]
                and filings[pid]["metal"] == p["metal"]
                and schedules.setdefault((pid, area), cents) == cents,
                "NV plan or within-area premium mismatch",
            )
            if pid.startswith("45142"):
                require(
                    cents
                    == [
                        int(prices[pid, area, b]["monthly_cents"]) for b in FEDERAL_AGES
                    ],
                    "NV SilverSummit federal rate conflict",
                )
            restricted = p["metal"] == "Catastrophic"
            payload.append(
                [
                    pid,
                    p["name"],
                    p["issuer"],
                    p["metal"],
                    area,
                    cents,
                    None,
                    None,
                    SOURCE,
                ]
            )
            rows.append(
                {
                    "state": "NV",
                    "year": 2027,
                    "county": county,
                    "county_name": name,
                    "plan_id": pid,
                    "original_id": original,
                    "carrier": p["issuer"],
                    "name": p["name"],
                    "metal": p["metal"],
                    "area": area,
                    "source_sha": digest,
                    "source_url": SOURCE,
                    "county_evidence": scope,
                    "catastrophic_restrictions": restricted,
                    "amounts": cents,
                }
            )
    pairs = unique(rows, lambda r: (r["county"], r["plan_id"]))
    require(
        not changes
        and len(data) == 17
        and len(schedules) == 281
        and len(pairs) == 1016
        and len({pid for _, pid in pairs}) == 119
        and len(service) == 959
        and service.keys() <= pairs.keys()
        and sum(r["catastrophic_restrictions"] for r in rows) == 23
        and sum(r["original_id"] != r["plan_id"] for r in rows) == 21,
        "NV coverage changed",
    )
    return data, rows


def browser(data):
    html = Path(__file__).with_name("marketplace_individual.html").read_text()
    for old, new in [
        (
            "New Mexico Office of Superintendent of Insurance 2027 workbook",
            "Nevada Division of Insurance 2027 individual on-exchange rate search",
        ),
        ("New Mexico", "Nevada"),
        (
            "The regulator lists the same amounts for tobacco and non-tobacco use.",
            "These are on-exchange, non-tobacco rates only. Catastrophic plans have separate eligibility requirements.",
        ),
        (
            "Each listing identifies its rating area and source column.",
            "Choose Individual, 2027, on-exchange, county and age in the rate search.",
        ),
        (" · Rate pages ", " · Rating area "),
        ("View filed rates", "Open rate search"),
        (
            "carrier+' · '+level",
            "carrier+' · '+level+(level==='Catastrophic'?' · Restricted eligibility':'')",
        ),
        (
            "PLAN_DATA",
            json.dumps([data, {}, AGES, SOURCE], separators=(",", ":")).replace(
                "<", r"\u003c"
            ),
        ),
    ]:
        require(old in html, "NV browser template changed")
        html = html.replace(old, new)
    return html


def write(folder):
    data, rows = rates(folder)
    html = browser(data)
    with (
        reservation(50_000_000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="nv-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "NV") / "individual.parquet"
        db.execute(
            """copy (select * exclude(amounts), null::varchar standard_terms,
          unnest(?) age_band, unnest(amounts) monthly_cents,
          null::integer tobacco_monthly_cents from (select rec.* from unnest(?) t(rec))
          order by county, plan_id, monthly_cents) to ? (compression zstd)""",
            [AGES, rows, str(dest)],
        )
        require(
            db.execute(
                """select count(*),count(distinct(county,plan_id,age_band)),
          count(monthly_cents),count(tobacco_monthly_cents) from read_parquet(?)""",
                [str(dest)],
            ).fetchone()
            == (51816, 51816, 51816, 0),
            "NV output cell counts",
        )
        page = out / "index.html"
        page.write_text(html)
        meta = {
            "private": True,
            "source": SOURCE,
            "review": PIN,
            "identity_manifest": hashfile(folder / "manifest.json"),
            "age21_approval_source": hashfile(PROOF),
            "import_review": hashfile(EXCEPTIONS),
            "county_sources": {r["county"]: r["source_sha"] for r in rows},
            "scope": "2027 individual on-exchange gross monthly non-tobacco only. County schedules from retained DOI imports, not fresh extractions. No ZIP or individual eligibility inference. No benefit, network or variant transfer.",
            "tobacco_available": False,
            "catastrophic_restricted_offerings": 23,
            "regional_corrections": 21,
            "offerings": len(rows),
            "plans": 119,
            "age_cells": 51816,
            "county_scope": {"DOI and RBIS": 959, "DOI only": 57},
            "title_basis": "DOI names only. Federal filing titles can differ, including KP NV Bronze 5900 (41094NV0030064) listed as 5850 in URR. No filing terms imported.",
            "individual": {"NV": hashfile(dest)},
            "web": hashfile(page),
        }
        (out / "manifest.json").write_text(json.dumps(meta, indent=2))
        print(out)


if __name__ == "__main__":
    write(Path(sys.argv[1]))
