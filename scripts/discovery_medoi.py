"""Audit Maine 2027 individual filing and rate evidence. No inferred offer or premium."""

import argparse
import csv
import io
import json
import re
import subprocess
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zipfile import ZipFile

from scripts.discovery_rates import AGES, URL, digest, require

SERFF = {
    "48396": "ATEM-134962217",
    "96667": "HPHC-134972423",
    "33653": "MECH-134922366",
    "11593": "HPHC-134972429",
    "90214": "UHLC-134927480",
    "65667": "UHLC-134927524",
}
BOI = "https://www.maine.gov/pfr/insurance/"
URLS = {
    "rate_filings": BOI + "legal/upcoming-hearings/public-access-to-aca-filings",
    "scope": BOI
    + "sites/maine.gov.pfr.insurance/files/inline-files/2027-ratesummary.pdf",
    "service_areas": BOI + "sites/maine.gov.pfr.insurance/files/inline-files/493.pdf",
    "calculator": BOI
    + "consumers/health-insurance-for-individuals-and-families/rate-calculator-instructions",
    "public_serff": "https://filingaccess.serff.com/sfa/home/ME",
    "county": "https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/me-gra",
    "curve": "https://www.cms.gov/cciio/resources/regulations-and-guidance/downloads/final-guidance-regarding-age-curves-and-state-reporting-12-16-16.pdf",
    "2027_urr": "https://www.cms.gov/files/zip/urr-puf-2027.zip",
    "2026_control": "https://www.cms.gov/files/zip/py2026-puf-20260327.zip",
    "2026_premiums": "https://www.cms.gov/files/zip/mainesbepuf2026.zip",
    "2027_preliminary": URL,
    "hphc_grid": "https://www.harvardpilgrim.org/public/docs/2027-product-grid-me-ind-on",
    "withdrawal": "https://www.coverme.gov/cho",
}
PINS = {
    "urr2027.zip": "4ede85770aad3f85ceb3c1b038a37dc994f4c80e1ec8a27f2425ca304c79ba94",
    "urr2026.zip": "9575fccc0ec23044446d806cabde461805f3667799924912d7bdd7b0e0d00093",
    "mainesbepuf2026.zip": "8366e430c262063acb0aff27d1450e63ec049236ce1af63aa1a5372585ab5f2d",
    "curve.pdf": "5563e6d8fd19fcd397037c5c8e83c9a891b2cada7eb3e1473c21da60eacfc060",
    "areas.html": "dc7802e87d5e8ea0a65ed735810cd854a1b097fe48c88d97a94001a12b7cdeb7",
}


def curve(path):
    text = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "4", "-l", "4", path, "-"], text=True
    )
    rows = re.findall(r"\b(0-14|64 and Older|\d{2})\s+([0-3]\.\d{3})\b", text)
    values = {age.replace("Older", "over"): Decimal(v) for age, v in rows}
    require(
        len(rows) == len(values) == len(AGES)
        and set(values) == set(AGES)
        and values["21"] == 1,
        "Review age curve",
    )
    return values


def county_map(path, geo):
    table = re.findall(
        r"Rating Area ([1-9])</p></td><td><p[^>]*>([A-Za-z]+)</p>", path.read_text()
    )
    found = {name + " County": area for area, name in table}
    require(
        len(table) == len(found) == 16
        and found == {name: area for name, area, _ in geo.values()},
        "CMS county rating area drift",
    )
    return {fips: found[name] for fips, (name, _, _) in geo.items()}


def cents(text):
    amount = Decimal(text.replace("$", "").replace(",", "")) * 100
    require(amount > 0 and amount == int(amount), "Unexpected dollar precision")
    return int(amount)


def urr(path, year):
    tables = {}
    with ZipFile(path) as z:
        for i in (1, 2, 3):
            (k,) = [
                name
                for name in z.namelist()
                if name.startswith(f"PUF_WKSH{i}_") and name.endswith(".csv")
            ]
            with io.TextIOWrapper(z.open(k), encoding="cp1252") as f:
                tables[i] = [
                    r
                    for r in csv.DictReader(f)
                    if r["STATE"] == "ME"
                    and r["EFF_DT"] == f"01/01/{year}"
                    and r["MARKET"] == "Individual"
                    and r["STATUS"] == "Submission Complete"
                    and r.get("CYCLE", "Annual") == "Annual"
                ]
    submissions = {}
    factors = {}
    plans = {}
    for r in tables[1]:
        issuer = r["ISSUER_ID"]
        require(issuer not in submissions, "Duplicate issuer")
        if year == 2027:
            require(r["SERFF_TRK_NUM"] == SERFF[issuer], "SERFF mismatch")
        submissions[issuer] = r
    for i in (2, 3):
        for r in tables[i]:
            issuer = r["ISSUER_ID"]
            header = submissions[issuer]
            require(
                r["TEMPLATE_ID"] == header["TEMPLATE_ID"]
                and r["STATUS_DT"] == header["STATUS_DT"]
                and r.get("SUB_TRK_NUM", header["SUB_TRK_NUM"])
                == header["SUB_TRK_NUM"],
                "Template mismatch",
            )
            if i == 3:
                m = re.fullmatch(r"Rating Area ([1-5])", r["RATE_AREA_ID"])
                require(
                    m and (issuer, m[1]) not in factors,
                    "Duplicate or unknown rating area",
                )
                factors[issuer, m[1]] = Decimal(r["R_AREA_FACT"])
            elif r["EXCHANGE"] == "Yes" and r["PLAN_CAT"] != "Terminated":
                pid = r["PLAN_ID"]
                require(
                    pid not in plans
                    and pid.startswith(issuer + "ME")
                    and r["EFF_DT_PLAN"] == r["EFF_DT"],
                    "Plan year mismatch",
                )
                plans[pid] = r
    if year == 2027:
        require(
            set(submissions) == set(SERFF)
            and Counter(p[:5] for p in plans)
            == {"48396": 24, "96667": 14, "33653": 15},
            "Unknown Maine filings",
        )
    return submissions, factors, plans


def rate_check(cached, area, age):
    """Residual versus a printed filing. Never use the computed value as a price."""
    return int(
        (Decimal(cached) * area * age).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    )


def scope(pid, grid):
    if pid.startswith("48396ME"):
        return "preliminary twin, exchange variant required"
    if pid.startswith("33653ME"):
        return "withdrawn"
    require(pid.startswith("96667ME"), "Unknown participation")
    return "on-grid, counties unknown" if pid in grid else "issuer grid conflict"


def schedules(year, files, plans, areas, ages):
    rates = {}
    if year == 2026:
        with (
            ZipFile(files["prior"]) as z,
            io.TextIOWrapper(z.open("MERates05052026.csv"), encoding="cp1252") as f,
        ):
            for r in csv.DictReader(f):
                pid = r["PLAN ID"]
                if not pid.startswith(("48396ME071", "96667ME031")):
                    continue
                key = pid, r["RATING AREA ID"].removeprefix("Rating Area "), r["AGE"]
                require(
                    r["TOBACCO"] == "No Preference"
                    and r["RATE EFFECTIVE DATE"] == "2026-01-01"
                    and r["QHP_NON_QHP_TYPE_ID"] == "Both"
                    and key not in rates,
                    "Control market drift",
                )
                rates[key] = cents(r["INDIVIDUAL RATE"])
    else:
        with files["rates"].open() as f:
            for r in csv.DictReader(f):
                if r["state"] != "ME":
                    continue
                key = r["hios_id"], r["area"], r["age_band"]
                require(
                    key not in rates
                    and not r["tobacco_monthly_cents"]
                    and r["tobacco_rule"] == "No Preference",
                    "Unexpected tobacco rate",
                )
                rates[key] = int(r["monthly_cents"])
    results = defaultdict(dict)
    for (pid, area, age), observed in rates.items():
        base = (
            Decimal(
                plans[pid]["CLBR_PLAN_ADJ_IDX_RT"].replace("$", "").replace(",", "")
            )
            * 100
        )
        delta = observed - rate_check(base, areas[pid[:5], area], ages[age])
        results[pid, area][age] = delta
    require(all(set(r) == set(AGES) for r in results.values()), "Missing age band")
    return results


def write(path, rows):
    with path.open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return {"sha256": digest(path), "rows": len(rows)}


def run(raw, docs, out):
    files = {
        "2026": raw / "urr2026.zip",
        "2027": raw / "urr2027.zip",
        "prior": raw / "mainesbepuf2026.zip",
        "county": docs / "areas.html",
        "curve": docs / "curve.pdf",
        "geo": Path("site/us/data/ME.json"),
        "grid": Path("build/discovery-hphc/crosswalk.json"),
        "rates": Path("build/discovery-rates/rates.csv"),
        "areas": Path("build/discovery-ky/rbis/offerings.csv"),
    }
    hashes = {str(p): digest(p) for p in files.values()}
    require(
        all(hashes[str(p)] == PINS[p.name] for p in files.values() if p.name in PINS),
        "Audit source drift",
    )
    ages = curve(files["curve"])
    geography = county_map(files["county"], json.loads(files["geo"].read_bytes()))
    grid = {
        r["hios_id"]
        for k, r in json.loads(files["grid"].read_bytes())["documents"].items()
        if k.endswith("-01")
    }
    with files["areas"].open() as f:
        offers = [r for r in csv.DictReader(f) if r["state"] == "ME"]
    counties = defaultdict(list)
    for r in offers:
        pid, c, area = r["hios_id"], r["county"], r["rating_area"]
        require(
            r["year"] == "2027"
            and r["issuer"] == "48396"
            and r["partial"] == "0"
            and not r["zips"]
            and area == geography[c]
            and c not in counties[pid, area],
            "Partial or duplicate county",
        )
        counties[pid, area].append(c)
    history = {}
    annual = {}
    for year in (2026, 2027):
        data = urr(files[str(year)], year)
        annual[year] = data
        _, factors, plans = data
        history[year] = schedules(year, files, plans, factors, ages)
    for year in (2026, 2027):
        keys = {(p, a) for p, a in history[year] if p.startswith("48396ME")}
        require(
            keys == counties.keys() and len(keys) == 40 and len(offers) == 128,
            "Review Anthem area scope",
        )
    require(
        len(history[2026]) == 110 and len(history[2027]) == 40,
        "Review premium controls",
    )
    headers, factors, plans = annual[2027]
    require(
        {pid for pid in plans if pid.startswith("96667ME")} - grid
        == {"96667ME0310178", "96667ME0310179"}
        and len(grid) == 12,
        "Review held IDs",
    )
    out.mkdir(parents=True, exist_ok=False)
    records = [
        {
            "issuer": k,
            "company": r["COMPANY"],
            "submission": r["SUB_TRK_NUM"],
            "serff": r["SERFF_TRK_NUM"],
            "status": r["STATUS"],
            "status_date": r["STATUS_DT"],
            "load_date": r["LOAD_DT"],
            "filing_exchange_ids": sum(p.startswith(k) for p in plans),
            **{f"factor_{i}": factors[k, str(i)] for i in range(1, 6)},
        }
        for k, r in sorted(headers.items())
    ]
    catalog = [
        {
            "hios_id": pid,
            "name": r["PLAN_NAME"],
            "serff": SERFF[pid[:5]],
            "submission": r["SUB_TRK_NUM"],
            "determination": r["DETERMINATION"],
            "scope": scope(pid, grid),
            "index_cents": cents(r["CLBR_PLAN_ADJ_IDX_RT"])
            if not pid.startswith("33653")
            else "",
        }
        for pid, r in sorted(plans.items())
    ]
    checks = []
    counts = {}
    for year, result in history.items():
        for issuer in sorted({p[:5] for p, _ in result}):
            errors = []
            for (pid, area), by_age in sorted(result.items()):
                if pid[:5] != issuer:
                    continue
                errors.extend(by_age.values())
                checks.append(
                    {
                        "year": year,
                        "hios_id": pid,
                        "area": area,
                        "preliminary_counties": " ".join(sorted(counties[pid, area]))
                        if year == 2027
                        else "",
                        "ages": len(by_age),
                        "exact": sum(v == 0 for v in by_age.values()),
                        "min_residual_cents": min(by_age.values()),
                        "max_residual_cents": max(by_age.values()),
                        "age21_residual_cents": by_age["21"],
                        "age40_residual_cents": by_age["40"],
                    }
                )
            counts[f"{year}_{issuer}"] = {
                "cells": len(errors),
                "exact": errors.count(0),
                "min_residual_cents": min(errors),
                "max_residual_cents": max(errors),
            }
    outputs = {
        n: write(out / n, v)
        for n, v in (
            ("individual.csv", records),
            ("filing_scope.csv", catalog),
            ("calibration.csv", checks),
        )
    }
    report = {
        "checked": "2026-12-25",
        "scope": "Maine 2027 individual, all 6 filings, no approved premium or final eligibility assigned",
        "urls": URLS,
        "inputs": hashes,
        "outputs": outputs,
        "diagnostics": counts,
        "limits": "Signed residual = observed minus calibrated filing rate in cents. 2026 controls from CMS SBE rates. 2027 observations from preliminary Plan Finder. No fabricated HPHC price rows. County fields reflect only preliminary Anthem twins. SERFF and Bureau calculator returned 403. Filing IDs independently match CMS and indexed Bureau tables. CHO withdrawal supersedes the filing.",
    }
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print(counts, outputs, digest(manifest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--raw", type=Path, default=Path("/mnt/benefitpredict/raw/parity20")
    )
    parser.add_argument("--docs", type=Path, default=Path("build/discovery-medoi"))
    parser.add_argument("--out", type=Path, required=True)
    run(**vars(parser.parse_args()))
