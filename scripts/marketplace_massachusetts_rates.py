"""Massachusetts issuer changes and filing diagnostics, never a retail price surface."""

import csv
import json
import re
import tempfile
from decimal import Decimal
from io import TextIOWrapper
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import duckdb

from scripts.marketplace_connecticut import URR, URR_SHA, URR_URL
from scripts.marketplace_kentucky import urr
from scripts.marketplace_minnesota_rates import pdf
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PRIOR = ROOT / "staging/national-coverage/ma2027-iztty2nl"
RAW = ROOT / "raw/national-coverage/ma2027estimate"
BOARD = ROOT / "raw/national-coverage/ma2027/board.pdf"
BOARD_URL = "https://betterhealthconnector.com/wp-content/uploads/board_meetings/2026/09-10-26/Health-Connector-September-2026-Board-Presentation-091026.pdf"
BOARD_SHA = "9ca099b48905760e02550dd34a79ef8e7347cc7737f0a7efda91532165ab52a9"
RATES = "https://www.mass.gov/info-details/2027-health-insurance-rates"
RATES_SHA = "c12ab97776ac774968e3dcf4871c2d8d70359b619d803574b3700b1b34d2e33a"
TABLE = "https://www.mass.gov/doc/cy2027-final-rate-summary-tables/download"
TABLE_SHA = "aef243269914b5b69750f441eec07d5aabf41bb2656db7dd687545dd22219af7"
ISSUERS = {
    "59763": "Tufts Health Public Plans, Inc.",
    "88806": "Fallon Community Health Plan, Inc.",
}


def board_summary(text):
    require(
        "Unsubsidized Non-Group Premium Changes" in text
        and "after aging" in text
        and "August 2026" in text,
        "Wrong board page",
    )
    nums = [int(x.replace(",", "")) for x in re.findall(r"\$([\d,]+)", text)]
    require(nums == [1225, 975, 702, 649, 395, 727], "Board values")
    return dict(
        zip(("Platinum", "Gold", "Silver", "Bronze", "Catastrophic", "Total"), nums)
    )


def enrollment():
    submissions = {}
    with ZipFile(URR) as z:
        (file,) = [n for n in z.namelist() if n.startswith("PUF_WKSH2_")]
        with TextIOWrapper(z.open(file), encoding="cp1252") as stream:
            for r in csv.DictReader(stream):
                if (
                    r["STATE"] != "MA"
                    or r["ISSUER_ID"] not in ISSUERS
                    or r["EFF_DT"] != "01/01/2027"
                ):
                    continue
                require(
                    r["STATUS"] == "Submission Complete", "Unexpected filing status"
                )
                attributes = {
                    "submission": r["SUB_TRK_NUM"],
                    "change_fraction": r["RT_CHG_CUM_SUB"],
                }
                market = submissions.setdefault(r["ISSUER_ID"], {}).setdefault(
                    r["MARKET"], {"members": 0, **attributes}
                )
                require(
                    all(market[k] == v for k, v in attributes.items()),
                    "Mixed rate filing",
                )
                market["members"] += int(r["CUR_ENR"].replace(",", ""))
    return submissions


def inputs(prior):
    rates = urr("MA", 2027)
    with duckdb.connect(config={"threads": 1}) as d:
        rows = d.execute(
            "select distinct plan_id,submission,filing_name from read_parquet(?) where not premium_ready and year=2027 and state='MA'",
            [str(prior / "plans.parquet")],
        ).fetchall()
    require(len(rows) == 12, "MA plan inventory")
    result = {}
    for pid, submission, filing in rows:
        p = rates[pid]
        require(
            p["submission"] == submission
            and p["name"] == filing
            and p["issuer"] in ISSUERS,
            "Wrong plan submission",
        )
        result[pid] = {
            "submission": submission,
            "serff": p["serff"],
            "calibrated_index_cents": int(p["base"] * 100),
            "area_factors": {
                area: str(factor) for area, factor in p["area_factors"].items()
            },
            "premium_ready": False,
        }
    require(
        sum(len(r["area_factors"]) for r in result.values()) == 48,
        "Wrong count of rating areas",
    )
    return result


def workbook(path):
    with ZipFile(path) as z:
        strings = [
            "".join(c.itertext())
            for c in ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
        ]
        for row in ElementTree.fromstring(z.read("xl/worksheets/sheet1.xml")).findall(
            ".//{*}row"
        ):
            cells = {}
            for cell in row.findall("{*}c"):
                value = cell.findtext("{*}v")
                if not value:
                    continue
                cells[re.match("[A-Z]+", cell.get("r"))[0]] = (
                    strings[int(value)] if cell.get("t") == "s" else value
                )
            if cells:
                yield cells


def approved(rows, text):
    require(
        rows[0]["A"] == "Merged Market Summary of Final 2027 Rates"
        and rows[4]["B"] == "Annual Weighted Average Base Rate Change",
        "Wrong table",
    )
    html = text.split("Final Merged Market Rates Effective for 2027")[-1].split(
        "</table>"
    )[0]
    require("Approved Weighted Average Base Rate Change" in html, "Wrong rate section")
    rates = {}
    for row in rows[5:13]:
        name = row["A"].strip()
        label = name.replace("Blue Cross and Blue Shield", "Blue Cross Blue Shield")
        if name.startswith("Harvard"):
            label = label.removesuffix(".")
        members = round(Decimal(row["C"]))
        pct = f"{Decimal(row['B']) * 100:.1f}%"
        require(
            f"<td>{label}</td><td>{members:,}</td><td>{pct}</td>" in html
            and name not in rates,
            "Final web rate disagrees",
        )
        rates[name] = {
            "merged_approved_change_fraction": row["B"],
            "reported_percent": pct,
            "reported_members": members,
        }
    require(
        len(rates) == 8
        and sum(v["reported_members"] for v in rates.values()) == 697848,
        "MA enrollment",
    )
    return rates


def build():
    sources = {
        RATES: (RAW / "rates.html", RATES_SHA),
        TABLE: (RAW / "summary.bin", TABLE_SHA),
        BOARD_URL: (BOARD, BOARD_SHA),
        URR_URL: (URR, URR_SHA),
    }
    for path, sha in sources.values():
        require(hashfile(path) == sha, "Review inputs")
    manifest = PRIOR / "metadata.json"
    require(
        hashfile(manifest)
        == "4dff53f606f8b0cc0d440ef3e84e0707f86bba447cc1f261a64e8f4f2fdc0648"
        and hashfile(PRIOR / "plans.parquet")
        == json.loads(manifest.read_bytes())["files"]["plans.parquet"],
        "MA input drift",
    )
    rates = approved(
        list(workbook(RAW / "summary.bin")), (RAW / "rates.html").read_text()
    )
    markets = enrollment()
    for issuer, name in ISSUERS.items():
        require(
            markets[issuer].keys() == {"Individual", "Small Group"}
            and sum(r["members"] for r in markets[issuer].values())
            == rates[name]["reported_members"],
            "Merged enrollment disagreement",
        )
        rates[name].update(issuer_id=issuer, submissions=markets[issuer])
    report = {
        "private": True,
        "source_urls": {u: s for u, (p, s) in sources.items()},
        "prior": str(PRIOR),
        "prior_sha": hashfile(manifest),
        "cache_mtime": {u: p.stat().st_mtime for u, (p, s) in sources.items()},
        "approved_merged_market": rates,
        "filing_inputs": inputs(PRIOR),
        "exchange_average_dollars_pmpm_after_aging": board_summary(
            pdf(BOARD, "-f", "32", "-l", "32")
        ),
        "premium_offerings": 0,
        "scope": "Merged market weighted changes, projected average non-group premiums by metal and filing inputs only. No plan price schedules.",
        "failures": {
            "https://betterhealthconnector.com/get-an-estimate": "access restriction HTTP 403",
            "https://fallonhealth.org/~/media/Files/SBC/1Jan2027/Catastrophic2027SBC.ashx": "access restriction HTTP 403, online document reviewed",
            "https://www.tuftshealthplan.com/documents/tufts-health-direct-plans/2027-direct-catastrophic-sbc": "4.5 MB local limit exceeded, online document reviewed",
            "individual rate schedules": "insufficient matching evidence",
        },
    }
    with reservation(2000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="ma2027rates-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        path = out / "report.json"
        path.write_text(json.dumps(report, indent=2))
        print(out, hashfile(path))


if __name__ == "__main__":
    build()
