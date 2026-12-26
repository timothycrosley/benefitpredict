"""Reconcile reported CT individual premiums without constructing an age curve."""

import csv
import json
import re
import subprocess
from pathlib import Path

from scripts.marketplace_connecticut import AREAS, REPORT, REPORT_SHA, URR_SHA
from scripts.marketplace_ct_benchmark import PID
from scripts.marketplace_handoff import ARCHIVE, RATES, checked
from scripts.marketplace_kentucky import model, urr
from scripts.marketplace_newmexico import AGES
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

PDF = ROOT / "raw/national-coverage/ct2027/ahct.pdf"
RATES_DIR = ROOT / "reports/national-coordination/discovery/rbis-rates-v1-zc19vgg3"
SILVER = "86545CT1330001"
CATASTROPHIC = "86545CT1590001"


def reports():
    require(hashfile(PDF) == REPORT_SHA, "AHCT report changed")
    pages = (
        subprocess.check_output(["pdftotext", "-layout", str(PDF), "-"])
        .decode()
        .split("\f")
    )

    def text(page):
        return " ".join(pages[page - 1].split())

    require(
        "Individual On-Exchange" in text(38)
        and "45 -Year-Old" in text(38)
        and "Age 21 Rate" in text(52),
        "AHCT report scope",
    )
    require(
        "account for the effect of aging" in text(55)
        and "29 in 2027" in text(96)
        and "Single, Age 28" in text(57)
        and "Single, Age 28" in text(84)
        and "Auto Renew Before Subsidy" in text(84)
        and text(84).count("Silver PPO Silver PPO Standard") == 8,
        "AHCT illustration age",
    )
    county_names = [v[0] for v in AREAS.values()]
    order = [
        x for pair in zip(county_names[:4], county_names[4:], strict=True) for x in pair
    ]
    require(
        [
            name
            for _, name in sorted((text(38).index(name), name) for name in county_names)
        ]
        == order,
        "County column order",
    )
    ranges = {}
    for metal in ("Gold", "Silver", "Bronze", "Catastrophic"):
        bands = re.findall(metal + r"\s+\$(\d+) - \$(\d+)", pages[37])
        for name, (lo, hi) in zip(order, bands, strict=True):
            ranges[name, metal] = (int(lo), int(hi))
    examples = {}
    for county, (name, cents) in AREAS.items():
        row = re.search(
            re.escape(name)
            + r" CBI Choice Silver Standard POS CBI Choice Silver Standard POS \$[\d.]+ \$(\d+)\.(\d{2}) ",
            text(52),
        )
        require(row and int(row[1] + row[2]) == cents, "AHCT benchmark cents")
        for page in (57, 58, 84):
            r = re.search(
                re.escape(name) + r"(?: \d+%)? \$[\d,]+ \$([\d,]+) ", text(page)
            )
            require(r is not None, "AHCT single-household row")
            examples[county, page] = int(r[1].replace(",", ""))
        require(
            examples[county, 58] == ranges[name, "Silver"][1],
            "AHCT rounded benchmark cross-check",
        )
    return ranges, examples


def schedules(rows, expected):
    result = {}
    for r in rows:
        if r["state"] != "CT":
            continue
        k = r["hios_id"], r["area"]
        band = r["age_band"].replace("64 and over", "64+")
        values = result.setdefault(k, {})
        require(
            k in expected
            and band in AGES
            and band not in values
            and r["tobacco_rule"] == "No Preference"
            and not r["tobacco_monthly_cents"]
            and r["monthly_cents"].isdigit()
            and int(r["monthly_cents"]) > 0,
            "CT schedule conflict",
        )
        values[band] = int(r["monthly_cents"])
    require(
        result.keys() == expected and all(set(v) == set(AGES) for v in result.values()),
        "Partial CT schedule",
    )
    return result


def audit(folder):
    meta = checked(folder, RATES)
    require(meta["sha256"] == ARCHIVE, "CMS archive changed")
    plans = urr("CT", 2027)
    require(
        len(plans) == 22
        and {p for p, x in plans.items() if x["metal"] == "Silver"} == {SILVER, PID}
        and {p for p, x in plans.items() if x["metal"] == "Catastrophic"}
        == {CATASTROPHIC},
        "CT individual roster",
    )
    geography = json.loads(Path("site/us/data/CT.json").read_bytes())
    mapping = {c: geography[c][1] for c in AREAS}
    require(
        mapping == {c: str(i) for i, c in enumerate(AREAS, 1)}, "CT rating geography"
    )
    with (folder / "rates.csv").open(newline="") as f:
        pre = schedules(
            csv.DictReader(f),
            {
                (pid, a)
                for pid in plans
                if pid.startswith("86545")
                for a in mapping.values()
            },
        )
    ranges, examples = reports()
    cells = []
    for pid, plan in plans.items():
        for c, area in mapping.items():
            series = pre.get((pid, area))
            limits = ranges[AREAS[c][0], plan["metal"]]
            diagnostic = {
                "source": REPORT,
                "sha": REPORT_SHA,
                "urr_sha": URR_SHA,
                "serff": plan["serff"],
                "page38_age45_dollars": limits,
                "age_schedule": "preliminary only" if series else "missing",
                "full_rate_ready": False,
            }
            if pid in (PID, SILVER):
                diagnostic.update(
                    age29_example_dollars=examples[c, 57 if pid == PID else 84],
                    example_page=57 if pid == PID else 84,
                )
            if pid == PID:
                diagnostic.update(
                    benchmark_page=52,
                    benchmark_age21_cents=AREAS[c][1],
                    page58_example_dollars=examples[c, 58],
                )
            if series:
                age45 = (series["45"] + 50) // 100
                require(
                    limits[0] <= age45 <= limits[1], "CT age-45 outside reported range"
                )
                if pid == SILVER:
                    require(
                        age45 == limits[0]
                        and (series["29"] + 50) // 100 == examples[c, 84],
                        "CT silver example conflict",
                    )
                diagnostic.update(
                    archive_sha=ARCHIVE,
                    age45_endpoint=age45 in limits,
                    age45_preliminary_cents=series["45"],
                    age21_preliminary_cents=series["21"],
                    age21_difference_cents=series["21"] - model(plan, area),
                )
            cells.append(
                (
                    pid,
                    c,
                    area,
                    len(series or {}),
                    json.dumps(diagnostic, sort_keys=True),
                )
            )
    data = [json.loads(r[-1]) for r in cells if r[3]]
    require(
        len(data) == 88
        and sum(x["age45_endpoint"] for x in data) == 39
        and sum(x["age21_difference_cents"] != 0 for x in data) == 87,
        "CT rate audit changed",
    )
    return cells


def apply(db, folder):
    if folder is None:
        saved = db.execute(
            "select version from imported where name='ct_individual'"
        ).fetchone()
        if not saved:
            return
        folder = saved[0]
    rows = audit(Path(folder))
    require(
        {(p, c) for p, c, *_ in rows}
        == set(db.execute("select plan,county from official_supply where state='CT'")),
        "CT authority",
    )
    with db:
        db.execute(
            "create table if not exists ct_individual_review(plan,county,area,preliminary_bands,detail,primary key(plan,county)) without rowid"
        )
        db.execute("delete from ct_individual_review")
        db.executemany("insert into ct_individual_review values(?,?,?,?,?)", rows)
        db.execute("insert or ignore into source values(?,?)", (REPORT, REPORT_SHA))
        db.execute("replace into imported values('ct_individual',?)", (str(folder),))
