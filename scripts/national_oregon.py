"""Oregon's 2027 marketplace workbook supplies premiums for age 40 only."""

import argparse
import json
import re
import urllib.request
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

US = Path(__file__).resolve().parents[1] / "site/us"
SOURCE = "https://dfr.oregon.gov/healthrates/Documents/2027-plan-comparison-table.xlsx"
FACTORS = "https://dfr.oregon.gov/healthrates/Documents/rate-filings/bridespan-rate-tables-individual-2027.pdf#page=2"
# Rating factors in thousandths for 0-14, then each age through 64+.
CURVE = (
    [635] * 7
    + [1000] * 4
    + [
        1004,
        1024,
        1048,
        1087,
        1119,
        1135,
        1159,
        1183,
        1198,
        1214,
        1222,
        1230,
        1238,
        1246,
        1262,
        1278,
        1302,
        1325,
        1357,
        1397,
        1444,
        1500,
        1563,
        1635,
        1706,
        1786,
        1865,
        1952,
        2040,
        2135,
        2230,
        2333,
        2437,
        2548,
        2603,
        2714,
        2810,
        2873,
        2952,
        3000,
    ]
)
SERVICES = {
    "Primary care": "OPQ",
    "Specialist": "UVW",
    "X-rays": "AA AB AC",
    "Imaging": "AG AH AI",
    "Emergency room": "AM AN AO",
    "Generic drugs": "AY AZ BA",
    "Preferred brand drugs": "BE BF BG",
    "Non-preferred brand drugs": "BK BL BM",
    "Specialty drugs": "BQ BR BS",
    "Outpatient mental health": "BW BX BY",
    "Medical equipment": "CU CV CW",
}


def workbook(path):
    with ZipFile(path) as book:
        strings = [
            "".join(s.itertext())
            for s in ET.fromstring(book.read("xl/sharedStrings.xml"))
        ]
        assert any("40-year old" in s for s in strings)
        for row in ET.fromstring(book.read("xl/worksheets/sheet2.xml")).findall(
            ".//{*}row"
        ):
            result = {}
            for c in row:
                v = c.findtext("{*}v")
                if v is not None:
                    result[c.get("r").rstrip("0123456789")] = (
                        strings[int(v)].strip() if c.get("t") == "s" else v
                    )
            yield result


def rule(r, columns):
    a, b, c = columns.split() if " " in columns else columns
    copay, coins = float(r[a]), float(r[b]) * 100
    assert r[c] in ("After", "n/a") and copay >= 0 and 0 <= coins <= 100
    parts = []
    if copay:
        parts.append(f"${copay:g}")
    if coins:
        parts.append(f"{coins:g}% Coinsurance")
    return (" + ".join(parts) or "No Charge") + (
        " after deductible" if r[c] == "After" else ""
    )


def build(path, out):
    rows = list(workbook(path))
    assert rows[1]["D"] == "Plan ID number" and rows[1]["AG"].startswith("Imaging")
    columns = {v: k for k, v in rows[3].items() if re.fullmatch("[DE][A-Z]", k)}
    counties = json.loads((US / "data/OR.json").read_text())
    assert set(columns) == {v[0].removesuffix(" County") for v in counties.values()}
    out.mkdir(parents=True, exist_ok=True)
    for fips, (name, area, _) in counties.items():
        plans = []
        col = columns[name.removesuffix(" County")]
        for r in rows[4:]:
            if not r.get("D"):
                continue
            assert r["E"] in {"Both", "Off the Exchange"}
            if r["E"] != "Both" or not r[col]:
                continue
            assert re.fullmatch(r"\d{5}OR\d{7}", r["D"])
            premium = float(r[col])
            assert premium > 0
            ded = [int(r["I"])]
            if r["H"] == "No":
                ded.append(int(r["J"]))
            plans.append(
                {
                    "id": r["D"],
                    "name": r["C"],
                    "issuer": r["B"],
                    "type": "",
                    "metal": r["F"],
                    "network": "",
                    "rating": None,
                    "hsa": r["G"] == "Yes",
                    "referral": "Check with insurer",
                    "ded": ded,
                    "max": [int(r["M"])],
                    "rates": {area: [round(premium * 100 * f / 1278) for f in CURVE]},
                    "examples": [None] * 3,
                    "benefits": {s: rule(r, c) for s, c in SERVICES.items()},
                    "links": {
                        "Oregon plan comparison (Excel)": SOURCE,
                        "Age factors": FACTORS,
                    },
                }
            )
        assert plans and len(plans) == len({p["id"] for p in plans})
        (out / (fips + ".json")).write_text(
            json.dumps({"year": 2027, "plans": plans}, separators=(",", ":")) + "\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    path = args.cache / "or27.xlsx"
    if not path.exists():
        with urllib.request.urlopen(SOURCE, timeout=120) as r:
            data = r.read()
        path.write_bytes(data)
    build(path, US / "data/OR27")
