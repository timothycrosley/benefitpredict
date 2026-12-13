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
# Page 1, in-network, retail 30-day fills. None indicates the medical
# deductible is shared. A zero indicates a separate zero-dollar deductible.
# Each record also includes advanced radiology and its MRI/CT copay cap.
ADDITIONAL = {
    "Gold": (50, "5 35 60", "20% up to $100 after deductible", "75", 375),
    "Silver": (250, "10 50d 75d", "20% up to $200 after deductible", "75", 375),
    "Silver 73": (250, "10 50d 75d", "20% up to $100 after deductible", "75", 375),
    "Silver 87": (50, "10 25 40d", "20% up to $60 after deductible", "60", 360),
    "Silver 94": (0, "5 15 35", "20% up to $60", "50", 350),
    "Bronze": (None, "15 50 50%d", "50% up to $500 after deductible", "75d", 375),
    "Bronze Lite": (None, "20%d 20%d 20%d", "20% after deductible", "20%d", None),
    "Bronze HDHP": (
        None,
        "20%d 25%d 30%d",
        "30% up to $500 after deductible",
        "20%d",
        None,
    ),
}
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


def family_thresholds(text, ded, rx, limit):
    # The first amount in each row is in-network. AHCT's 2027 plan
    # features specify embedded deductibles, including for Bronze HDHP.
    rows = re.findall(
        r"^\s*(Individual|Family)\s+(N/A|\$[0-9,]+)", text.split("\f")[0], re.MULTILINE
    )
    if [name for name, _ in rows] != ["Individual", "Family"] * 3:
        raise ValueError("Review Connecticut family schedule")
    amounts = [
        None if amount == "N/A" else int(amount[1:].replace(",", ""))
        for _, amount in rows
    ]
    if amounts[::2] != [ded, rx, limit] or amounts[1::2] != [
        2 * ded,
        None if rx is None else 2 * rx,
        2 * limit,
    ]:
        raise ValueError("Review Connecticut family amounts")
    return {
        "ded": [amounts[:2]] + ([] if rx is None else [amounts[2:4]]),
        "max": [amounts[4:]],
    }


def build(cache):
    counties = None
    schedules = {}
    for label, (url, digest) in FILES.items():
        path = fetch(cache / url.split("/")[-1], url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review changed CT document: " + label)
        if label == "report":
            counties = ranges(
                subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
            )
        else:
            schedules[label] = subprocess.check_output(
                ["pdftotext", "-layout", "-f", "1", "-l", "1", path, "-"], text=True
            )
    if not counties or len(counties) != 8:
        raise ValueError("Incomplete Connecticut rating areas")
    plans = []
    for name, ded, limit, fees in STANDARD:
        rx, tiers, fourth, imaging, cap = ADDITIONAL[name]
        benefits = dict(
            zip(SERVICES, [*map(rule, fees.split()), "No Charge"], strict=True)
        )
        benefits.update({"MRI or CT scan": rule(imaging), "PET scan": rule(imaging)})
        for i, price in enumerate([*map(rule, tiers.split()), fourth], 1):
            benefits[f"Tier {i} retail drugs"] = price
        plans.append(
            {
                "name": name,
                "ded": [ded] if rx is None else [ded, rx],
                "max": [limit],
                "family": family_thresholds(schedules[name], ded, rx, limit),
                "benefits": benefits,
                **(
                    {"annualCopayCaps": {"MRI or CT scan": cap, "PET scan": 400}}
                    if cap
                    else {}
                ),
                "source": FILES[name][0],
            }
        )
    save(
        SITE / "standards/CT2027.json",
        {
            "counties": counties,
            "plans": plans,
            "source": FILES["report"][0],
            "familySource": "https://agency.accesshealthct.com/wp-content/uploads/2026/04/BOD-Presentation-04162026-1.pdf#page=35",
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    build(parser.parse_args().cache)
