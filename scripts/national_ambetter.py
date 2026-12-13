"""Verify Ambetter 2026 exchange schedules against the brochure grid and SBCs."""

import csv
import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_sbc import fetch

GRID = "https://www.ambetterhealth.com/content/dam/centene/Centene%20Corporate/web-files/Grid/2026-AMB-Grid-Brochure-V5.csv"
SOURCES = json.loads(
    Path(__file__).with_name("national_ambetter_sources.json").read_bytes()
)

# Reviewed Network Provider columns, pages 2–5. Office, specialist, office lab,
# urgent care, hospital coinsurance, then retail tiers 1a, 1b, 2, 3 and 4.
# Percentages and d-suffixed dollar amounts follow the deductible.
GROUPS = {
    "KY0020002 KY0030002": "0% 0% 0% 0% 0% 0% 0% 0% 0% 0%",
    "KY0020003 KY0030003": "40 90 50 50 50% 3 30 45% 45% 50%",
    "KY0020005 KY0030005": "30 60 30 60 40% 3 20 55 45% 50%",
    "KY0020006 KY0030013 IL0140061": "50 100 25 75 0% 0% 0% 0% 0% 0%",
    "KY0020007 KY0030007": "40 85 50 60 50% 3 15 75 45% 50%",
    "KY0020009 KY0030009": "15 35 15 35 20% 3 15 30 25% 30%",
    "KY0020010 KY0030010 IL0140064 IL0150059": "35 55 35 45 35% 3 15 60 45% 50%",
    "KY0020012 KY0030012": "40 60 40 50 50% 3 15 75 45% 50%",
    "IL0140063 IL0150058": "40 85 50 60 50% 3 15 75 250 650",
    "IL0140071 IL0150071": "25 60 40% 50 40% 3 20 40 250 500",
    "IL0140074 IL0150073": "40 80 40% 60 40% 20 20 40 80d 350d",
    "IL0140075 IL0150074": "30 60 25% 45 25% 15 15 30 60 250",
}
RULES = {key: terms for group, terms in GROUPS.items() for key in group.split()}


def charge(value):
    if value == "0%":
        return "No Charge after deductible"
    if value.endswith("%"):
        return value + " after deductible"
    if value.endswith("d"):
        return "$" + value[:-1] + " after deductible"
    return "$" + value


def benefits(pid):
    (
        office,
        specialist,
        lab,
        urgent,
        coins,
        preferred,
        generic,
        brand,
        other,
        specialty,
    ) = map(charge, RULES[pid[5:]].split())
    return {
        "Primary care": office,
        "Specialist": specialist,
        "Eligible preventive care": "No Charge",
        "Outpatient mental health": office,
        "Lab tests": lab,
        "Urgent care": urgent,
        **{
            name: coins
            for name in (
                "X-rays",
                "Imaging",
                "Emergency room",
                "Emergency ambulance",
                "Outpatient facility fee",
                "Outpatient surgery professional fee",
                "Inpatient hospital stay",
                "Inpatient physician and surgery fees",
                "Medical equipment",
            )
        },
        "Preferred generic drugs": preferred,
        "Generic drugs": generic,
        "Preferred brand drugs": brand,
        "Non-preferred generic drugs": other,
        "Non-preferred brand drugs": other,
        "Specialty drugs": specialty,
    }


def verify(cache, plan):
    pid = plan["id"]
    url = f"https://api.centene.com/SBC/2026/{pid}-01.pdf"
    path = fetch(cache / "2026" / (pid + ".pdf"), url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != SOURCES[pid]:
        raise ValueError("Review new Ambetter summary " + url)
    text = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
    first = text.split("\f")[0]
    amounts = [int(s.replace(",", "")) for s in re.findall(r"\$([\d,]+)", first)][-4:]
    if (
        pid + "-01" not in text
        or "On Exchange Plan" not in first
        or "01/01/2026" not in first
        or "12/31/2026" not in first
        or amounts != plan["family"]["ded"][0] + plan["family"]["max"][0]
        or plan["ded"] != [amounts[0]]
        or plan["max"] != [amounts[2]]
    ):
        raise ValueError(pid)
    return pid, {
        "url": url,
        "ded": amounts[0],
        "max": amounts[2],
        "benefits": benefits(pid),
    }


def build(cache):
    grid = fetch(cache / "2026.csv", GRID)
    ids = {
        r["HiosID"][:-3]
        for r in csv.DictReader(grid.read_text(encoding="utf-8-sig").splitlines())
        if r["HiosID"].endswith("-01") and r["BGCSRVariance"] == "Standard Cost Share"
    }
    for state, prefix in [("IL", "27833IL"), ("KY", "72001KY")]:
        plans = {
            p["id"]: p
            for file in (SITE / "data" / state).glob("*.json")
            for obj in [json.loads(file.read_bytes())]
            if obj["year"] == 2026
            for p in obj["plans"]
            if p["id"].startswith(prefix)
        }
        if not plans.keys() <= ids or plans.keys() != {
            pid for pid in SOURCES if pid.startswith(prefix)
        }:
            raise ValueError(state)
        with ThreadPoolExecutor(4) as pool:
            verified = dict(pool.map(lambda p: verify(cache, p), plans.values()))
        path = SITE / "standards" / (state + "2026.json")
        data = (
            json.loads(path.read_bytes())
            if state == "IL"
            else {"year": 2026, "plans": {}, "designs": {}}
        )
        data["ambetter"] = dict(sorted(verified.items()))
        save(path, data)


if __name__ == "__main__":
    import sys

    build(Path(sys.argv[1]))
