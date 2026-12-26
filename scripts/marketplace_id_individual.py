"""Private Idaho insurer schedules. The separate DOI observations contain age 40 only."""

import csv
import json
import re
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

import duckdb

from scripts.marketplace_federal_individual import AGES, SITE, page
from scripts.marketplace_federal_individual import URL as FEDERAL_RATE
from scripts.marketplace_kentucky import unique, urr
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

DISCOVERY = ROOT / "reports/national-coordination/discovery"
AUDIT = DISCOVERY / "id-identities-v1-aj6_jh96/audit.json"
PIN = "966c96cf198e010e02126b1c84f3b01c371dcd40f28ce3f08359a1b2a255ed09"
PRELIMINARY = DISCOVERY / "vt-dc-id-ri-v1-g3f2renk/rates.csv"
CARRIER = "St. Luke's Health Plan, Inc."
TITLE = "St Luke's Health Plan "
BOOK_NAME = "blt403696d161a56e25"
SOURCE = "https://www.stlukeshealthplan.org/assets/" + BOOK_NAME


def cents(value):
    # Calamine returns Excel doubles, including e.g. 436.78999999999996.
    require(
        type(value) in (float, int)
        and value > 0
        and abs(value * 100 - round(value * 100)) < 1e-7,
        "ID Excel precision",
    )
    return round(value * 100)


def workbook(rows):
    require(
        "2027" in rows[0][0]
        and [r[1] for r in rows[5:9]]
        == [92170, date(2027, 1, 1), date(2027, 12, 31), "Age-Based Rates"]
        and rows[11][:6]
        == [
            "Plan ID*",
            "Rating Area ID*",
            "Tobacco*",
            "Age*",
            "Individual Rate*",
            "Individual Tobacco Rate*",
        ],
        "ID issuer workbook scope",
    )
    result = {}
    for pid, label, rule, age, base, tobacco, *_ in rows[13:]:
        if not pid:
            continue
        require(
            re.fullmatch("92170ID017000[1-6]", pid)
            and re.fullmatch("Rating Area [345]", label)
            and rule == "Tobacco User/Non-Tobacco User",
            "ID issuer row scope",
        )
        bands = result.setdefault((pid, label[-1]), {})
        if age == "64 and over":
            age = "64+"
        if type(age) in (int, float) and age == int(age):
            age = str(int(age))
        require(
            age in AGES and age not in bands and cents(tobacco) >= cents(base),
            "ID issuer age or tobacco",
        )
        bands[age] = (cents(base), cents(tobacco))
    require(
        len(result) == 18 and all(v.keys() == set(AGES) for v in result.values()),
        "ID incomplete rate schedule",
    )
    return {
        k: tuple(map(list, zip(*(v[b] for b in AGES), strict=True)))
        for k, v in result.items()
    }


def verified_alias(p, c, area, amount, audit, filings):
    raw = p["id"]
    if not p["localId"]:
        require(
            re.fullmatch("[0-9]{5}ID[0-9]{7}", raw) and raw in filings,
            "ID catalog identity",
        )
        return raw
    a = audit["plans"][raw]
    pid = a["hios_id"]
    f = filings[pid]
    require(
        a["counties"][c] == {"doi_age_40_cents": amount, "rating_area": area}
        and a["name"] == p["name"]
        and a["metal"] == p["metal"] == f["metal"]
        and a["issuer"].removesuffix(" Health Service") == p["issuer"]
        and a["filing_name"] == f["name"]
        and a["submission"] == f["submission"],
        "ID county filing identity",
    )
    cms = a["cms_2027"]
    if cms:
        require(
            cms["hios_id"] == pid
            and cms["name"] == a["name"]
            and cms["year"] == "2027"
            and cms["exchange"] in ("Both", "On the Exchange"),
            "ID identity cross-check",
        )
    else:
        require(
            pid.startswith("91278ID")
            and a["category"] == "Renewing"
            and a["filing_name"] == p["name"],
            "ID Molina renewal",
        )
    return pid


def catalog(cache):
    # Optional XLS reader is only required to replay this private build.
    from scripts.national_idaho import BASE, DOCS, LUKE_PLANS, CalamineWorkbook, parse

    require(__debug__ and hashfile(AUDIT) == PIN, "ID identity audit")
    audit = json.loads(AUDIT.read_bytes())
    index = SITE / "ID.json"
    require(
        hashfile(index) == audit["sha256"]["site/us/data/ID.json"]
        and hashfile(PRELIMINARY)
        == audit["sha256"]["build/discovery-synthetic/rates.csv"],
        "ID controls",
    )
    rates = unique(
        (r for r in csv.DictReader(PRELIMINARY.open()) if r["state"] == "ID"),
        lambda r: (r["hios_id"], r["area"], r["age_band"]),
    )
    path = cache / (BOOK_NAME + ".xls")
    require(DOCS[BOOK_NAME] == [SOURCE, hashfile(path)], "ID issuer workbook changed")
    prices = workbook(
        CalamineWorkbook.from_path(str(path))
        .get_sheet_by_name("Rate Table")
        .to_python()
    )
    filings = urr("ID", 2027)
    data, rows, age40, aliases, diff = {}, [], [], set(), Counter()
    for c, (name, area, _) in json.loads(index.read_bytes()).items():
        n = (int(c[-3:]) + 1) // 2
        control = audit["inputs"][c]
        html = cache / f"{n}.html"
        local = SITE / "ID27" / (c + ".json")
        require(
            hashfile(html) == control["doi_sha256"]
            and hashfile(local) == control["site_sha256"]
            and control["url"] == BASE.format(n),
            "ID county provenance",
        )
        body = html.read_text()
        require(
            "non-tobacco use rate for a 40-year-old individual" in body, "ID age scope"
        )
        observations = unique(parse(body, name), lambda r: r[:3])
        doc = json.loads(local.read_bytes())
        require(doc["year"] == 2027, "ID county year")
        for p in doc["plans"]:
            company = p["issuer"]
            issuer = (
                "Blue Cross of Idaho Health Service"
                if company == "Blue Cross of Idaho"
                else company
            )
            amount = observations.pop((issuer, p["name"], p["metal"]))[3]
            require(
                p["rates"][area][26] == amount
                and p["links"]["County rates"] == control["url"],
                "ID DOI comparison",
            )
            pid = verified_alias(p, c, area, amount, audit, filings)
            row = {
                "state": "ID",
                "year": 2027,
                "county": c,
                "county_name": name,
                "area": area,
                "plan_id": pid,
                "original_id": p["id"],
                "name": p["name"],
                "carrier": company,
                "metal": p["metal"],
                "county_source": control["url"],
                "county_sha": control["doi_sha256"],
            }
            if company != CARRIER:
                if p["localId"]:
                    aliases.add((p["id"], c))
                    if audit["plans"][p["id"]]["cms_2027"]:
                        for i, age in enumerate([*AGES[:-1], "64 and over"]):
                            prelim = int(rates[pid, area, age]["monthly_cents"])
                            if prelim != p["rates"][area][i]:
                                diff[pid[:5]] += 1
                age40.append(
                    {
                        **row,
                        "age_band": "40",
                        "monthly_cents": amount,
                        "tobacco": False,
                        "identity_basis": "Independent Idaho identity audit"
                        if p["localId"]
                        else "Retained catalog",
                    }
                )
                continue
            suffix = p["name"].removeprefix(TITLE)
            sbc, num, *_ = LUKE_PLANS[suffix]
            title = suffix.replace("5000 Rx 1500", "5000/1500 Rx")
            require(
                pid == f"92170ID017000{num}"
                and filings[pid]["name"] == "St. Luke's Health Plan " + title
                and filings[pid]["metal"] == p["metal"]
                and p["links"]["Carrier rates (XLS)"] == SOURCE
                and p["links"]["Summary of benefits"] == DOCS[sbc][0]
                and hashfile(cache / (sbc + ".pdf")) == DOCS[sbc][1],
                "ID issuer plan crosswalk",
            )
            base, tobacco = prices[pid, area]
            require(base == p["rates"][area], "ID published age schedule conflict")
            rows.append(
                {
                    **row,
                    "source_url": SOURCE,
                    "source_sha": DOCS[BOOK_NAME][1],
                    "base": base,
                    "tobacco": tobacco,
                }
            )
            data.setdefault(c, [name, area, []])[2].append(
                [pid, p["name"], company, p["metal"], area, base, tobacco, None]
            )
        require(not observations, "ID unmatched age-40 record")
    require(
        aliases == {(k, c) for k, a in audit["plans"].items() for c in a["counties"]}
        and len(aliases) == 610
        and diff == audit["county_age_differences"]
        and sum(diff.values()) == 8807,
        "ID audit scope",
    )
    require(
        len(data) == 20
        and len(rows) == 100
        and len({r["plan_id"] for r in rows}) == 5
        and len(age40) == 1874
        and len({r["plan_id"] for r in age40}) == 138
        and len({(r["county"], r["plan_id"]) for r in rows + age40}) == 1974,
        "ID coverage",
    )
    return rows, age40, data


def browser(data):
    text = page("Idaho", {}, data)
    for old, new in [
        (FEDERAL_RATE, SOURCE),
        ("CMS 2027 Rate PUF", "St. Luke’s 2027 rate workbook"),
        ("CMS rating area", "Rating area"),
        (
            "The standard plan variant is shown. Catastrophic plans have separate eligibility requirements.",
            "Only five St. Luke’s exchange plans with complete issuer schedules are shown. Other carriers are omitted. County listings cannot establish availability at your address.",
        ),
    ]:
        require(old in text, "ID browser template drift")
        text = text.replace(old, new)
    return text


def build(cache):
    rows, age40, data = catalog(cache)
    html = browser(data)
    with (
        reservation(50_000_000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="id-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "ID") / "individual.parquet"
        db.execute(
            """copy (select * exclude(base,tobacco),null::varchar standard_terms,unnest(?) age_band,
           unnest(base) monthly_cents,unnest(tobacco) tobacco_monthly_cents
           from (select rec.* from unnest(?) t(rec))) to ? (compression zstd)""",
            [AGES, rows, str(dest)],
        )
        other = out / "doi_age40_only.parquet"
        db.execute(
            "copy (select rec.* from unnest(?) t(rec)) to ? (compression zstd)",
            [age40, str(other)],
        )
        require(
            db.execute(
                """select count(*),count(distinct(county,plan_id,age_band)),
              countif(monthly_cents<=tobacco_monthly_cents) from read_parquet(?)""",
                [str(dest)],
            ).fetchone()
            == (5100,) * 3
            and db.execute(
                """select count(*),countif(not tobacco and age_band='40')
              from read_parquet(?)""",
                [str(other)],
            ).fetchone()
            == (1874, 1874),
            "ID output drift",
        )
        web = out / "index.html"
        web.write_text(html)
        meta = {
            "private": True,
            "source": SOURCE,
            "source_sha": rows[0]["source_sha"],
            "individual": {"ID": hashfile(dest)},
            "web": hashfile(web),
            "counties": 20,
            "plans": 5,
            "listings": 100,
            "age_cells": 5100,
            "independent_identity_sha": PIN,
            "reviewed_local_id_pairs": 610,
            "preliminary_age_differences_excluded": 8807,
            "separate_observations": {
                "file": other.name,
                "sha": hashfile(other),
                "plans": 138,
                "listings": 1874,
                "scope": "Idaho DOI nonsmoker age 40 only. Preserve original IDs and separate identity review. No estimates or preliminary rate amounts included.",
            },
            "scope": "Only St. Luke’s five exchange plans with direct issuer age schedules. No residence, plan eligibility, provider participation or benefit inference.",
        }
        (out / "manifest.json").write_text(json.dumps(meta, indent=2))
        print(out)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
