"""Private DC CareFirst 2027 issuer premiums. Keep proposals and rounded controls separate."""

import csv
import json
import re
import subprocess
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_kentucky import unique, urr
from scripts.marketplace_newmexico import AGES
from scripts.national_dc import CHART, DISB, HASHES, RATES, SITE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/parity20"
RATES_FILE = RAW / "filing-f3d2163eb257deae"
DISB_FILE = RAW / "filing-70ac72e8f67403ce"
BASE = Path("/home/timothycrosley/Projects/benefitpredict/build")
BENEFITS = BASE / "cf27/dc-2027-cds1218.pdf"
FILINGS = BASE / "parity20/filings-2027.csv"
REVIEW = ROOT / "reports/national-coordination/discovery/vt-dc-id-ri-v1-g3f2renk"
PIN = "e35233978150bba661b0f10ce9d146170f3acecedf6b7c1835efb0d375d751f6"
COLUMNS = {18: [3, 4, 1, 2, 5, 6], 19: [9, 10, 7, 8, 11, 12, 13]}
# Low and high cells at ages 27, 40 and 55 in the DISB FINAL table.
# Catastrophic at 40/55 uses the single HMO plan's average, since low/high show #REF!.
CHECKS = {
    "PPO": [
        (457, 613, 1090),
        (466, 625, 1111),
        (542, 727, 1293),
        (621, 833, 1481),
        (664, 890, 1582),
        (752, 1009, 1793),
    ],
    "HMO": [
        (414, 555, 986),
        (435, 583, 1036),
        (505, 678, 1205),
        (565, 758, 1347),
        (610, 818, 1453),
        (697, 935, 1662),
        (216, 289, 514),
    ],
}
CAVEAT = "CareFirst lists Young Adult coverage for people under 30 or with a hardship exemption. Medicare eligibility restrictions apply at 65 or older and for people under 65 with disabilities."


def schedule(page, body):
    require(
        "2027 Washington, D.C. Rates" in body
        and "Rates are valid January 1–December 31, 2027 only." in body
        and "not eligible for Medicare" in body,
        "DC document period",
    )
    if page == 19:
        require(
            "under the age of 30" in body and "hardship exemption" in body,
            "DC eligibility",
        )
    rows = []
    for line in body.splitlines():
        cells = line.split()
        if len(cells) < 2 or not cells[1].startswith("$"):
            continue
        age, *prices = cells
        require(
            len(prices) == len(COLUMNS[page])
            and all(re.fullmatch(r"\$[\d,]+\.\d\d", v) for v in prices),
            "DC rate columns",
        )
        rows.append(
            (age, [int(v[1:].replace(",", "").replace(".", "")) for v in prices])
        )
    require(
        [age for age, _ in rows]
        == ["0–20", *map(str, range(21, 65)), "65+*" if page == 18 else "65+**"]
        and rows[-1][1] == rows[-2][1],
        "DC age bands",
    )
    return {
        f"DC27-CF{k:02}": [rows[0][1][i]] * 7 + [v[i] for _, v in rows[1:-1]]
        for i, k in enumerate(COLUMNS[page])
    }


def amounts():
    require(
        hashfile(RATES_FILE) == HASHES["care"]
        and hashfile(BENEFITS) == HASHES["chart"]
        and hashfile(DISB_FILE) == HASHES["dc0"],
        "DC official PDF changed",
    )
    pages = subprocess.check_output(
        ["pdftotext", "-layout", str(RATES_FILE), "-"], text=True
    ).split("\f")
    return {k: v for n in COLUMNS for k, v in schedule(n, pages[n - 1]).items()}


def prepare():
    require(
        hashfile(REVIEW / "evidence.json") == PIN
        and hashfile(FILINGS)
        == "8d58d347019b129de892cbd360e643a6ca5ca40cf37c567d3b15afd53d6bd6a3"
        and hashfile(SITE / "data/DC.json")
        == "301a9740e645d2f245f9fe8a4d0d00e2f8bb13498ab8b37bad481b0b90c5cdf9",
        "DC evidence drift",
    )
    proof = json.loads((REVIEW / "evidence.json").read_bytes())
    dc = proof["DC"]
    path = SITE / "data/DC27/11001.json"
    require(
        hashfile(path) == dc["source_hashes"]["site/us/data/DC27/11001.json"]
        and hashfile(REVIEW / "dc-public.json") == proof["files"]["dc-public.json"],
        "DC catalog control",
    )
    current = json.loads(path.read_bytes())
    plans = unique(current["plans"], lambda p: p["id"])
    roster = unique(
        json.loads((REVIEW / "dc-public.json").read_bytes())["roster"],
        lambda r: r["name"],
    )
    federal = urr("DC", 2027)
    with FILINGS.open(newline="") as f:
        filings = unique(
            (
                r
                for r in csv.DictReader(f)
                if r["state"] == "DC" and r["year"] == "2027"
            ),
            lambda r: r["hios_id"],
        )
    require(
        current["year"] == 2027
        and len(plans) == len(roster) == len(filings) == 24
        and filings.keys() == dc["links"].keys(),
        "DC controls",
    )
    rates = amounts()
    rows, payload, holds = [], [], {}
    by_network = {"PPO": [], "HMO": []}
    for pid, link in dc["links"].items():
        original = link["local_id"]
        p = plans.pop(original)
        filed = filings[pid]
        f = federal[pid]
        require(
            original == filed["base_calculator_id"]
            and filed["submission"] == f["submission"],
            "DC filing",
        )
        if pid.startswith("94506DC"):
            require(
                pid == original and not p["rates"] and len(link["schedule"]) == 51,
                "Review DC Kaiser updates",
            )
            holds[pid] = (
                "Indexed Silver table only, direct access restricted"
                if link["exact_exchange_age_table"]
                else "No verified final age schedule"
            )
            continue
        kind = p["type"]
        require(
            p["name"] == link["title"] == filed["name"] == f["name"]
            and p["metal"] == filed["metal"] == f["metal"]
            and kind == roster[p["name"]]["network"]
            and (
                (pid.startswith("78079DC021") and kind == "PPO")
                or (pid.startswith("86052DC040") and kind == "HMO")
            )
            and p["links"] == link["links"],
            "DC exact issuer, title and network type",
        )
        base = rates.pop(original)
        page = 18 if int(original[-2:]) <= 6 else 19
        url = RATES + f"#page={page}"
        require(
            p["rates"] == {"1": base} and p["links"]["Carrier rates"] == url,
            "DC premium mismatch",
        )
        by_network[kind].append(
            tuple((base[age - 14] + 50) // 100 for age in [27, 40, 55])
        )
        payload.append(
            [pid, p["name"], p["issuer"], p["metal"], str(page), base, None, None, url]
        )
        rows.append(
            {
                "state": "DC",
                "year": 2027,
                "county": "11001",
                "county_name": "District of Columbia",
                "area": "1",
                "plan_id": pid,
                "original_id": original,
                "name": p["name"],
                "carrier": p["issuer"],
                "metal": p["metal"],
                "source_url": url,
                "source_sha": HASHES["care"],
                "type": kind,
                "filing": f["submission"],
                "identity_basis": "Exact issuer, product type, URR title and metal. No HIOS in issuer rate table.",
                "catastrophic_restrictions": p["metal"] == "Catastrophic",
                "eligibility_note": CAVEAT,
                "base": base,
            }
        )
    require(
        not plans
        and not rates
        and len(rows) == 13
        and len(holds) == 11
        and all(sorted(v) == sorted(CHECKS[k]) for k, v in by_network.items()),
        "DC DISB example or universe drift",
    )
    return rows, {"11001": ["District of Columbia", "1", payload]}, holds


def browser(data):
    html = Path(__file__).with_name("marketplace_individual.html").read_text()
    for old, new in [
        (
            "New Mexico Office of Superintendent of Insurance 2027 workbook",
            "CareFirst 2027 District of Columbia rate booklet",
        ),
        ("New Mexico", "District of Columbia"),
        (
            "The regulator lists the same amounts for tobacco and non-tobacco use.",
            "Only CareFirst rates are shown. Separate tobacco rates are unavailable. "
            + CAVEAT,
        ),
        ("rating area and source column", "rating area and rate page"),
        (
            "carrier+' · '+level",
            "carrier+' · '+level+(level==='Catastrophic'?' · Restricted eligibility':'')",
        ),
        (
            "PLAN_DATA",
            json.dumps([data, {}, AGES, RATES], separators=(",", ":")).replace(
                "<", r"\u003c"
            ),
        ),
    ]:
        require(old in html, "DC template drift")
        html = html.replace(old, new)
    return html


def build():
    rows, data, holds = prepare()
    html = browser(data)
    with (
        reservation(10_000_000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="dc-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "DC") / "individual.parquet"
        db.execute(
            """copy (select * exclude(base),null::varchar standard_terms,unnest(?) age_band,
            unnest(base) monthly_cents,null::integer tobacco_monthly_cents from (select rec.* from unnest(?) t(rec)))
            to ? (compression zstd)""",
            [AGES, rows, str(dest)],
        )
        require(
            db.execute(
                """select count(*),count(distinct(plan_id,age_band)),count(tobacco_monthly_cents)
            from read_parquet(?)""",
                [str(dest)],
            ).fetchone()
            == (663, 663, 0),
            "DC export",
        )
        web = out / "index.html"
        web.write_text(html)
        meta = {
            "private": True,
            "individual": {"DC": hashfile(dest)},
            "web": hashfile(web),
            "source": RATES,
            "source_sha": HASHES["care"],
            "controls": {CHART: HASHES["chart"], DISB: HASHES["dc0"]},
            "review": PIN,
            "scope": "CareFirst gross monthly premiums. No separate tobacco quote or eligibility inference. "
            + CAVEAT,
            "plans": 13,
            "listings": 13,
            "age_cells": 663,
            "tobacco_available": False,
            "holds": holds,
        }
        (out / "manifest.json").write_text(json.dumps(meta, indent=2))
        print(out)


if __name__ == "__main__":
    build()
