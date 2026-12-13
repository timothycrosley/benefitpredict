"""Publish Connecticut standard designs separately from the historical plan catalog."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_sbc import fetch

FILES = json.loads(Path(__file__).with_name("national_ct_sources.json").read_bytes())
SERVICES = [
    "Primary care",
    "Specialist",
    "Mental health office visit",
    "Lab tests",
    "Diagnostic X-ray",
    "Medical equipment",
    "Urgent care",
    "Emergency room",
    "Outpatient hospital facility",
    "Ambulatory surgery center",
    "Eligible preventive visit",
]
# Access Health CT schedules, pp. 1–2. d indicates after deductible.
# Advanced imaging has separate annual caps. Do not substitute X-ray costs.
STANDARD = [
    ("Gold", 2000, 8500, "30 60 30 25 40d 30% 70 500 500d 300d"),
    ("Silver", 5500, 10550, "48 80 48 40 50d 40% 100 450d 500d 300d"),
    ("Silver 73", 5000, 9600, "48 80 48 25 40d 40% 100 450d 200d 100d"),
    ("Silver 87", 415, 3500, "35 50 35 25 30d 40% 35 150d 100d 60d"),
    ("Silver 94", 0, 2500, "15 30 15 20 25 40% 25 50 75 45"),
    ("Bronze", 8000, 12000, "60 120 60 40 40d 40%d 120 450d 500d 300d"),
    ("Bronze Lite", 8000, 12000, " ".join(["20%d"] * 10)),
    ("Bronze HDHP", 6500, 8500, " ".join(["20%d"] * 10)),
]


def rule(value):
    fee = value.removesuffix("d")
    return (fee if "%" in fee else "$" + fee) + (
        " after deductible" if value.endswith("d") else ""
    )


def ranges(text):
    pages = text.split("\f")
    if "45 -Year-Old" not in pages[37] or "On-Exchange" not in pages[37]:
        raise ValueError("Check age and market")
    rates = re.findall(r"(Gold|Silver|Bronze)\s+\$(\d+) - \$(\d+)", pages[37])
    if len(rates) != 24:
        raise ValueError("Check premium table")
    result = {}
    for index, (fips, (name, _, _)) in enumerate(
        sorted(json.loads((SITE / "data/CT.json").read_bytes()).items())
    ):
        county = name.removesuffix(" County")
        line = next(
            row
            for row in pages[51].splitlines()
            if row.strip().startswith(county + " ")
        )
        if "Choice Silver Standard POS" not in line:
            raise ValueError(line)
        benchmark = re.findall(r"\$(\d+\.\d\d)", line)[1]
        # Page 38 has two columns of four counties, in FIPS order down each column.
        col, block = divmod(index, 4)
        row = [
            r
            for r in pages[37].splitlines()
            if "Fairfield" in r
            or "Hartford" in r
            or "Litchfield" in r
            or "Middlesex" in r
        ][block]
        if re.split(r"\s{3,}", row.strip())[col] != county:
            raise ValueError(row)
        bands = {
            metal: [int(lo), int(hi)]
            for metal, lo, hi in rates[block * 6 + col : block * 6 + 6 : 2]
        }
        if set(bands) != {"Bronze", "Silver", "Gold"}:
            raise ValueError(bands)
        result[fips] = {"ranges": bands, "silver21": float(benchmark)}
    return result


def build(cache):
    counties = None
    for label, (url, digest) in FILES.items():
        path = fetch(cache / url.split("/")[-1], url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review changed CT document: " + label)
        if label == "report":
            counties = ranges(
                subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
            )
    if not counties or len(counties) != 8:
        raise ValueError("Incomplete Connecticut rating areas")
    plans = []
    for name, ded, limit, fees in STANDARD:
        plans.append(
            {
                "name": name,
                "ded": [ded],
                "max": [limit],
                "benefits": dict(
                    zip(SERVICES, [*map(rule, fees.split()), "No Charge"], strict=True)
                ),
                "source": FILES[name][0],
            }
        )
    save(
        SITE / "standards/CT2027.json",
        {"counties": counties, "plans": plans, "source": FILES["report"][0]},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    build(parser.parse_args().cache)
