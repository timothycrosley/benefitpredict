"""Refresh WA Attorney General complaint counts and OIC anonymous preapproval examples."""
import argparse
import csv
import io
import json
import math
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import httpx

AGO = "https://data.wa.gov/resource/gpri-47xz.json"
OIC = "https://data.wa.gov/api/views/fysr-7kwx/rows.csv?accessType=DOWNLOAD"
# These are business listings, not NAIC issuer numbers. Do not infer additional matches by substring.
BUSINESSES = {
    "ambetter": ("265404", "Ambetter from Coordinated Care"),
    "chpw": ("268920", "Community Health Plan of Washington"),
    "kaiser": ("71893", "Kaiser Permanente Washington"),
    "lifewise": ("277377", "Lifewise Health Plan of Washington"),
    "molina": ("258645", "Molina Healthcare"),
    "premera": ("106754", "Premera Blue Cross"),
    "regence": ("89898", "Regence Blue Shield"),
    "uhc": ("211674", "United Healthcare"),
    "wellpoint": ("333356", "Amerigroup/ WellPoint"),
}
# Selected examples from the OIC annual report, figures 5 and 17. The highest-approval
# and appeal tables overlap this one and must never be added to the request counts.
HIGH_VOLUME = "Codes with the highest total number of prior authorization requests during the previous plan year"
SERVICES = {
    "93306": "Echocardiogram", "E0601": "CPAP device", "73721": "Lower limb joint MRI",
    "70553": "Brain MRI", "74177": "Abdominal and pelvic CT", "72148": "Lower back MRI",
}
DRUGS = {
    "Semaglutide": r"OZEMPIC|RYBELSUS|WEGOVY|SEMAGLUTIDE",
    "Tirzepatide": r"TIRZEPATIDE|MOUNJARO|ZEPBOUND",
    "Lisdexamfetamine": r"VYVANSE|LISDEXAMFETA",
    "Dupilumab": r"DUPIXENT|DUPILUMAB",
    "Empagliflozin": r"JARDIANCE|EMPAGLIFLOZIN",
}


def complaints(rows, years):
    counts = {key: {} for key in BUSINESSES}
    index = {bid: key for key, (bid, _) in BUSINESSES.items()}
    for row in rows:
        key = index[row["business_id"]]
        year, n = int(row["openedyear"]), int(row["total"])
        if (row["business"] != BUSINESSES[key][1] or row["businesscategory"] != "Insurance"
                or n < 1 or year not in years or year in counts[key]):
            raise ValueError(f"Review complaint mapping or count for {key} in {year}")
        counts[key][year] = n
    if any(not any(y in entry for entry in counts.values()) for y in years):
        raise ValueError("Missing a full complaint year")
    return {k: dict(name=name, businessId=bid, counts=[counts[k].get(y) for y in years])
            for k, (bid, name) in BUSINESSES.items()}


def authorizations(rows):
    rows = list(rows)
    year = max(int(r["Year"]) for r in rows)
    groups = defaultdict(list)
    times = defaultdict(list)
    for r in rows:
        if int(r["Year"]) != year or r["Request"] != HIGH_VOLUME:
            continue
        if r["Service category"] == "Prescription Drugs":
            names = r["Drug name"] + " " + r["Drug brand names"]
            matches = [drug for drug, pattern in DRUGS.items() if re.search(pattern, names, re.I)]
            if len(matches) > 1:
                raise ValueError("Ambiguous drug mapping")
            key = matches[0] if matches else None
        else:
            key = SERVICES.get(r["Code"])
        if not key:
            continue
        requests, rate = int(r["Number of requests per code"]), float(r["Approval rate"])
        if requests < 0 or not 0 <= rate <= 1 or not r["Carrier"]:
            raise ValueError(f"Invalid prior authorization data for {key}")
        if requests:
            groups[key].append((requests, rate, r["Carrier"]))
            # Each response type has its own denominator. Blank values may mean
            # the insurer did not report a time for this request type.
            for kind in ("Standard", "Expedited"):
                count = int(r.get(f"{kind} - Number of requests") or 0)
                hours = r.get(f"{kind} - Avg response time")
                if count < 0 or count > requests:
                    raise ValueError(f"Review {kind} counts for {key}")
                if count and hours:
                    value = float(hours)
                    if value < 0 or not math.isfinite(value):
                        raise ValueError(f"Review {kind} time for {key}")
                    times[key, kind].append((count, value, r["Carrier"]))
    examples = []
    for key in [*SERVICES.values(), *DRUGS]:
        rows = groups[key]
        total = sum(n for n, _, _ in rows)
        carriers = len({c for _, _, c in rows})
        if carriers < 2:
            raise ValueError(f"Review limited or missing data for {key} in {year}")
        rate = sum(n * r for n, r, _ in rows) / total
        examples.append(dict(name=key, requests=total, approvedPercent=round(100 * rate, 1), carriers=carriers))
        for kind in ("Standard", "Expedited"):
            observations = times[key, kind]
            if len({carrier for _, _, carrier in observations}) >= 2:
                n = sum(count for count, _, _ in observations)
                mean = sum(count * hours for count, hours, _ in observations) / n
                examples[-1][kind.lower()] = dict(requests=n, hours=round(mean, 1))
    return dict(year=year, examples=examples)


def collect(client):
    def get(url, **kwargs):
        return client.get(url, **kwargs).raise_for_status()

    # Use the source's last reported complaint date, excluding that partial calendar year.
    through = get(AGO, params={"$select": "max(openeddate) as latest"}).json()[0]["latest"][:10]
    end = int(through[:4])
    years = list(range(end - 3, end))
    ids = ",".join(f"'{bid}'" for bid, _ in BUSINESSES.values())
    fields = "business,business_id,businesscategory,openedyear"
    rows = get(AGO, params={
        "$select": fields + ",count(distinct id) as total",
        "$where": (f"businesscategory='Insurance' AND business_id IN ({ids}) "
                   f"AND openedyear >= '{years[0]}' AND openedyear < '{end}'"),
        "$group": fields, "$limit": 1000,
    }).json()
    entries = complaints(rows, years)
    pa = authorizations(csv.DictReader(io.StringIO(get(OIC).content.decode("utf-8-sig"))))
    return dict(checked=datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat(),
                years=years, businesses=entries, approval=pa)


def refresh(path):
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        result = collect(client)
    if path.exists():
        old = json.loads(path.read_text())
        if old["years"][-1] > result["years"][-1] or old["approval"]["year"] > result["approval"]["year"]:
            raise ValueError("Source year regressed")
        for key, previous in old["businesses"].items():
            for year, count in zip(old["years"], previous["counts"], strict=True):
                if count and year in result["years"]:
                    now = result["businesses"][key]["counts"][result["years"].index(year)]
                    if not now:
                        raise ValueError(f"Review missing complaint counts for {key} in {year}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        staged.write_text(json.dumps(result, indent=2) + "\n")
        staged.replace(path)


if __name__ == "__main__":
    from benefitpredict.regions.wa import wa_data_root

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=wa_data_root() / "king/data/complaints.json")
    refresh(cli.parse_args().out)
