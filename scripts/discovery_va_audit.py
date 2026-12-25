"""Compare Virginia CMS Plan Finder evidence with SCC, URR and earlier private reviews.

Read-only inputs. No enrollment decision, rate substitution or integration.
"""

import argparse
import csv
import io
import json
import re
import subprocess
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.discovery_va import ROOT, require, sha

APPROVAL = "https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/ratedataandmap2027.pdf"
CF = "https://individual.carefirst.com/"
CF_LINKS = {
    "plans.json": (
        "carefirst-resources/machine-readable/Plans.json",
        "8f9c0fb24cccc6217e19af0eb08e1decfaa80098a3808845b15814c7fb9d267d",
    ),
    "data.html": (
        "individuals-families/mandates-policies/machine-readable-data.page",
        "e8cd3550fa57e5dd52369be432bd3ace801648bfe0092dca9b0b4676d16bdc19",
    ),
    "file.html": (
        "individuals-families/mandates-policies/machine-readable-file.page",
        "0659ad9ee7bf5b937edca1effdcb3cf35b739fcd01de4f0e6c00ee31b3570ba9",
    ),
    "va.html": (
        "individuals-families/plans-coverage/medical/individual-family-medical-plans-va.page",
        "bef79ff1109dcbd9cae4268217775eef30050febfc695dcd72665685f02b2c82",
    ),
}
AGES = ("0-14", *map(str, range(15, 64)), "64 and over")
MARKETS = {
    "10207": "CFAP-134912220",
    "40308": "CFAP-134912313",
    "88380": "ATEM-134903117",
    "95185": "KPMA-134938101",
    "24251": "UHLC-134951898",
    "25922": "OHIN-134957618",
    "20507": "OPHL-134951183",
}
CARE = {"10207", "40308"}


def approvals(path):
    require(
        sha(path) == "9f66736d6c7976428c298c13fcc382bc0acfde22ea19ad4b7d0d90ebca169bd3",
        "SCC revision",
    )
    page = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "1", "-l", "1", path, "-"], text=True
    )
    rows = {}
    for line in page.split("INDIVIDUAL OFF HIX")[0].splitlines():
        match = re.search(
            r"([A-Z]{4}-\d{9})\s+(All|[\d, ]+?)\s+([\d.]+%)\s+([\d.]+%)", line
        )
        if match:
            serff, areas, request, approved = match.groups()
            rows[serff] = {
                "serff": serff,
                "areas": list(map(str, range(1, 13)))
                if areas == "All"
                else areas.split(", "),
                "requested_avg": request,
                "approved_avg": approved,
            }
    require(rows.keys() == set(MARKETS.values()), "Unexpected individual filings")
    return {issuer: rows[key] for issuer, key in MARKETS.items()}


def urr(path, decisions):
    require(
        sha(path) == "4ede85770aad3f85ceb3c1b038a37dc994f4c80e1ec8a27f2425ca304c79ba94",
        "URR revision",
    )

    def sheet(z, n):
        (name,) = [
            k
            for k in z.namelist()
            if k.startswith(f"PUF_WKSH{n}_") and k.endswith(".csv")
        ]
        with z.open(name) as src:
            for row in csv.DictReader(io.TextIOWrapper(src, encoding="cp1252")):
                if (
                    row["STATE"] == "VA"
                    and row["MARKET"] == "Individual"
                    and row["EFF_DT"] == "01/01/2027"
                    and row["STATUS"] == "Submission Complete"
                    and row["ISSUER_ID"] in decisions
                ):
                    yield row

    with ZipFile(path) as z:
        header = {r["SUB_TRK_NUM"]: r for r in sheet(z, 1)}
        for row in header.values():
            require(
                row["SERFF_TRK_NUM"] == decisions[row["ISSUER_ID"]]["serff"],
                "SERFF disagreement",
            )
        plans = {}
        areas = defaultdict(dict)
        for number in (2, 3):
            for row in sheet(z, number):
                sub = row["SUB_TRK_NUM"]
                require(
                    all(
                        header[sub][k] == row[k]
                        for k in ("ISSUER_ID", "TEMPLATE_ID", "STATUS_DT", "COMPANY")
                    ),
                    "URR mismatch",
                )
                if number == 3:
                    area = row["RATE_AREA_ID"].removeprefix("Rating Area ")
                    require(
                        area not in areas[sub] and Decimal(row["R_AREA_FACT"]) > 0,
                        "Area factor",
                    )
                    areas[sub][area] = Decimal(row["R_AREA_FACT"])
                elif row["EXCHANGE"] == "Yes" and row["PLAN_CAT"] != "Terminated":
                    pid = row["PLAN_ID"]
                    require(
                        pid not in plans
                        and pid.startswith(row["ISSUER_ID"] + "VA")
                        and row["EFF_DT_PLAN"] == row["EFF_DT"]
                        and Decimal(row["CLBR_FCTR_TOB"]) == 1,
                        "URR plan",
                    )
                    plans[pid] = row
    require(len(plans) == 85 and len(header) == len(decisions), "URR universe")
    for sub, row in header.items():
        require(
            set(areas[sub]) == set(decisions[row["ISSUER_ID"]]["areas"]),
            "SCC rating areas",
        )
    return plans, areas


def load_schedules(rows, expected):
    schedules = defaultdict(dict)
    for r in rows:
        key = (r["hios_id"], r["area"])
        require(
            r["age_band"] not in schedules[key]
            and r["tobacco_rule"] == "No Preference"
            and not r["tobacco_monthly_cents"]
            and int(r["monthly_cents"]) > 0,
            "Unexpected rate key, price or tobacco rule",
        )
        schedules[key][r["age_band"]] = int(r["monthly_cents"])
    require(
        set(schedules) == expected
        and all(set(a) == set(AGES) for a in schedules.values()),
        "Incomplete or extra rate schedule",
    )
    return schedules


def residuals(row, area_factor, curve, observed):
    # Only report differences. The rounded calibrated rate is not a quote.
    base = Decimal(row["CLBR_PLAN_ADJ_IDX_RT"].removeprefix("$").replace(",", ""))
    require(base > 0 and len(curve) == len(AGES), "Age curve")
    return [
        value
        - int((base * area_factor * f / 10).to_integral_value(rounding=ROUND_HALF_UP))
        for value, f in zip(observed, curve, strict=True)
    ]


def summarize(values):
    return {
        "cells": len(values),
        "exact": values.count(0),
        "min_cents": min(values),
        "max_cents": max(values),
    }


def carefirst(raw, missing, filings, benefits, curve, areas):
    for key, (_, digest) in CF_LINKS.items():
        require(sha(raw / key) == digest, "CareFirst source drift")
    page = (raw / "va.html").read_text()
    rows = [
        [
            re.sub("<[^>]+>", "", s).replace(",", "")
            for s in re.findall(r"<td[^>]*>(.+?)</td>", block, re.DOTALL)
        ]
        for block in re.findall(r"<tr[^>]*>(.+?)</tr>", page, re.DOTALL)
    ]
    out = {}
    for item in json.loads((raw / "plans.json").read_bytes()):
        pid = item["plan_id"]
        if pid not in missing:
            continue
        filing = filings[pid]
        require(
            pid not in out
            and item["plan_id_type"] == "HIOS-PLAN-ID"
            and 2027 in item["years"]
            and filing["PLAN_NAME"].startswith(item["marketing_name"].removesuffix("+"))
            and re.fullmatch(
                r"https://content\.carefirst\.com/sbc/\w+2027\.pdf", item["summary_url"]
            ),
            "CareFirst crosswalk",
        )
        design = benefits[pid]["design"]
        (record,) = [
            row for row in rows if row and row[0].startswith(design["name"] + " ")
        ]
        require(record[2] == "$" + str(design["ded"][0]), "Unexpected deductible")
        limit = int(record[3].removeprefix("$"))
        cents = benefits[pid]["monthly_cents"]
        require(bool(cents) == (filing["METAL"] != "Silver"), "Hold Silver premiums")
        out[pid] = {
            "summary_url": item["summary_url"],
            "network": design["network"],
            "formulary": item["formulary"],
            "guide_max": design["max"][0],
            "web_max": limit,
            "max_disagrees": limit != design["max"][0],
            "guide_source": design["source"],
            "guide_minus_urr": summarize(
                residuals(filing, areas[filing["SUB_TRK_NUM"]]["10"], curve, cents)
            )
            if cents
            else None,
        }
    require(set(out) == missing and len(out) == 12, "Missing CareFirst identifiers")
    return out


def records(path):
    with path.open() as f:
        yield from (r for r in csv.DictReader(f) if r["state"] == "VA")


def run(raw, rbis, rates, prior, archive):
    manifests = [
        json.loads((folder / "manifest.json").read_bytes()) for folder in (rbis, rates)
    ]
    geo, price = manifests
    require(
        geo["sha256"] == price["sha256"]
        and sha(rates / "rates.csv") == price["rates_sha256"],
        "CMS release mismatch",
    )
    for filename in ("plans.csv", "offerings.csv"):
        require(sha(rbis / filename) == geo["files"][filename], "CMS geography drift")
    decision = approvals(raw / "approval.pdf")
    filings, areas = urr(archive, decision)
    ref = ROOT / "site/us/premiums/VA2027.json"
    data = json.loads(ref.read_bytes())
    require(sha(ref) == geo["va_guide_sha256"], "VA premiums file drift")
    plans = {r["hios_id"]: r for r in records(rbis / "plans.csv")}
    require(
        len(plans) == 73
        and set(plans) == {pid for pid in filings if pid[:5] not in CARE},
        "Plan overlap",
    )
    for pid, r in plans.items():
        require(
            r["published"] == "Yes"
            and r["exchange"] == "Both"
            and r["effective"] == "2027-01-01"
            and r["expiration"] == "2027-12-31"
            and r["name"].replace("$0", "0 Dollar").casefold()
            == filings[pid]["PLAN_NAME"].casefold()
            and r["metal"].removeprefix("Expanded ") == filings[pid]["METAL"],
            "Plan drift " + pid,
        )
    meta = json.loads((prior / "metadata.json").read_bytes())
    for name in ("benefits.json", "footprints.parquet", "candidates.parquet"):
        require(sha(prior / name) == meta["files"][name], "Earlier review drift")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "96MB", "max_temp_directory_size": "0GB"}
    ) as db:
        footprints = {
            (issuer, county): set(z)
            for issuer, county, z in db.execute(
                "select issuer,county,zip_limits from read_parquet(?)",
                [str(prior / "footprints.parquet")],
            ).fetchall()
        }
        past = set(
            db.execute(
                "select plan_id,county from read_parquet(?) where state='VA' and year=2027",
                [str(prior / "candidates.parquet")],
            ).fetchall()
        )
    offers = {}
    for r in records(rbis / "offerings.csv"):
        pid, county = r["hios_id"], r["county"]
        zips = set(r["zips"].split())
        require(
            (pid, county) not in offers
            and r["issuer"] == pid[:5]
            and r["year"] == "2027"
            and zips == footprints[pid[:5], county]
            and bool(zips) == (r["partial"] == "1")
            and all(r[k] == plans[pid][k] for k in ("network", "service_area")),
            "SCC / CMS mismatch",
        )
        offers[pid, county] = r
    needed = {(pid, r["rating_area"]) for (pid, _), r in offers.items()}
    schedules = load_schedules(records(rates / "rates.csv"), needed)
    require(
        {p for p, _ in schedules} == set(plans) and len(offers) == 4986,
        "Missing service area",
    )
    deltas = defaultdict(list)
    by_plan = {}
    for (pid, area), table in sorted(schedules.items()):
        row = filings[pid]
        diff = residuals(
            row,
            areas[row["SUB_TRK_NUM"]][area],
            data["curve"],
            [table[a] for a in AGES],
        )
        deltas[pid[:5]].extend(diff)
        by_plan.setdefault(
            pid,
            {
                "network": plans[pid]["network"],
                "service_area": plans[pid]["service_area"],
                "validation": plans[pid]["validation"],
                "schedules": {},
            },
        )["schedules"][area] = summarize(diff)
    for issuer, d in decision.items():
        here = {k for k in offers if k[0][:5] == issuer}
        d.update(
            pairs=len(here),
            earlier_pairs=len(here & past),
            additional_pairs=len(here - past),
            partial=sum(offers[k]["partial"] == "1" for k in here),
        )
        if here:
            require(
                {offers[k]["rating_area"] for k in here} == set(d["areas"]),
                "Issuer area mismatch",
            )
            d["rbis_minus_urr"] = summarize(deltas[issuer])
    # Compare reference premiums without presuming all plans serve every ZIP.
    check = {}
    for county, refrow in data["counties"].items():
        options = defaultdict(list)
        for (pid, fips), r in offers.items():
            if fips == county:
                options[filings[pid]["METAL"]].append(
                    schedules[pid, r["rating_area"]]["40"]
                )
        bronze, silver = refrow["rates"][0]
        require(bronze % 12 == silver % 12 == 0, "Annual benchmark rounding")
        check[county] = [
            min(options["Bronze"]) - bronze // 12,
            sorted(options["Silver"])[1] - silver // 12,
        ]
    care = carefirst(
        raw / "cf",
        set(filings) - set(plans),
        filings,
        json.loads((prior / "benefits.json").read_bytes()),
        data["curve"],
        areas,
    )
    return {
        "private": True,
        "state": "VA",
        "year": 2027,
        "checked": "2026-12-25",
        "limitations": [
            "SCC approvals cover issuer averages. No age-specific approved rate sheet supplied.",
            "All residuals in monthly cents. Independent URR diagnostics only. Do not substitute estimates.",
            "Age 40 county minimum Bronze and second Silver use all rows before ZIP restrictions. RBIS lacks CareFirst. Sources and eligibility may differ.",
            "CareFirst SBC links in Plans.json only. Two sampled endpoints returned HTTP 412. The TiC page requires CAPTCHA.",
            "CareFirst website restricts Fairfax and Prince William counties east of Route 123. It does not enumerate Loudoun or Falls Church. Keep SCC ZIPs as intent only.",
        ],
        "sources": {
            "SCC": {"url": APPROVAL, "sha256": sha(raw / "approval.pdf")},
            "URR": {
                "url": "https://www.cms.gov/files/zip/urr-puf-2027.zip",
                "sha256": sha(archive),
            },
            "carefirst": {
                name: {"url": CF + uri, "sha256": digest}
                for name, (uri, digest) in CF_LINKS.items()
            },
            "rbis": geo["source"],
            "archive_sha256": geo["sha256"],
            "rates_sha256": price["rates_sha256"],
            "rbis_files": geo["files"],
            "prior": str(prior),
            "prior_sha256": sha(prior / "metadata.json"),
            "references_sha256": sha(ref),
        },
        "counts": {
            "rbis_plans": len(plans),
            "schedules": len(schedules),
            "cells": sum(map(len, deltas.values())),
            "pairs": len(offers),
            "earlier": len(set(offers) & past),
            "additional": len(set(offers) - past),
            "partial": sum(r["partial"] == "1" for r in offers.values()),
            "reference_matches": {
                "bronze": sum(v[0] == 0 for v in check.values()),
                "silver": sum(v[1] == 0 for v in check.values()),
                "both": sum(v == [0, 0] for v in check.values()),
            },
            "verified_premiums": 0,
        },
        "issuers": decision,
        "plans": by_plan,
        "carefirst": care,
        "age40_bronze_silver_minus_reference": check,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("raw", "rbis", "rates", "prior", "archive", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    require(
        args.output.resolve().is_relative_to((ROOT / "build").resolve()),
        "Use ignored build directory",
    )
    result = run(args.raw, args.rbis, args.rates, args.prior, args.archive)
    with args.output.open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    print(result["counts"], sha(args.output))
