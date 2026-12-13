"""Massachusetts 2027 Connector products and ConnectorCare schedules."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_sbc import fetch

PRODUCTS = "https://www.mass.gov/doc/coverages-available-for-individuals-and-small-groups-effective-on-or-after-january-1-2027/download"
GUIDE = "https://betterhealthconnector.com/wp-content/uploads/ConnectorCare-Shopping-Guide-2027-ENG.pdf"
CARRIERS = {
    2: "Blue Cross Blue Shield of Massachusetts",
    4: "WellSense",
    5: "Fallon Health",
    6: "Harvard Pilgrim",
    7: "Harvard Pilgrim",
    10: "Health New England",
    12: "Mass General Brigham",
    13: "Mass General Brigham",
    15: "Tufts Health Direct",
    16: "UnitedHealthcare",
}


def reviewed(cache, name, url, digest):
    path = fetch(cache / name, url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Review changed Massachusetts source {name}")
    return subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True)


def products(raw):
    result = {}
    for page, text in enumerate(raw.split("\f"), 1):
        for row in text.splitlines():
            if "YES" not in row:
                continue
            cells = re.split(r"\s{2,}", row.strip())
            name, metal, flag = cells[0], cells[-2], cells[-1]
            # Connector small-group-only flags and footnote 8 (individual
            # off-exchange access only). Exclude explicitly named group rows.
            if (
                flag
                in {
                    "YES1",
                    "YES2",
                    "YES8",
                    "YES9",
                    "YES13",
                    "YES15",
                    "YES17",
                    "YES19",
                    "YES21",
                    "YES23",
                    "YES26",
                    "YES29",
                    "YES30",
                }
                or "Small Group" in name
            ):
                continue
            if flag not in {
                "YES",
                "YESii",
                "YES3",
                "YES12",
                "YES16",
                "YES¹⁶",
                "YES24",
                "YES25",
                "YES28",
            }:
                raise ValueError(row)
            result.setdefault(CARRIERS[page], []).append(
                [name.removesuffix("ii"), metal.removesuffix("ii"), page]
            )
    if list(map(len, result.values())) != [6, 6, 6, 8, 9, 10, 6, 6]:
        raise ValueError("Review Massachusetts Connector product flags")
    return result


# Shopping guide, page 4, order preserved. A trailing ' drugs' selects
# the independent prescription spending limit in estimateCare.
SERVICES = [
    "Eligible preventive care",
    "Primary care",
    "Specialist",
    "Behavioral health office visit",
    "Rehabilitative speech therapy",
    "Rehabilitative physical or occupational therapy",
    "Emergency room",
    "Urgent care",
    "Outpatient surgery",
    "Inpatient hospital services",
    "MRI or CT scan",
    "Lab tests",
    "Diagnostic X-ray",
    "Skilled nursing facility",
    "Generic drugs",
    "Preferred brand drugs",
    "Non-preferred brand drugs",
    "Specialty drugs",
]


def schedules(raw):
    prices = [
        int(n.replace(",", "")) for n in re.findall(r"\$([\d,]+)", raw.split("\f")[3])
    ]
    if len(prices) != 13 + 2 * len(SERVICES) or prices[:13] != [
        0,
        55,
        107,
        158,
        242,
        750,
        1500,
        1500,
        3000,
        500,
        1000,
        750,
        1500,
    ]:
        raise ValueError("Review ConnectorCare guide")
    plans = []
    for i, name in enumerate(("2A and 2B", "3A, 3B and 3C")):
        med, rx = 5 + 2 * i, 9 + 2 * i
        plans.append(
            {
                "name": "ConnectorCare " + name,
                "types": ["2A", "2B"] if i == 0 else ["3A", "3B", "3C"],
                "source": GUIDE + "#page=4",
                "ded": [0],
                "max": [prices[med], prices[rx]],
                "family": {
                    "ded": [[0, 0]],
                    "max": [prices[med : med + 2], prices[rx : rx + 2]],
                },
                "benefits": {
                    service: f"${price}" if price else "No Charge"
                    for service, price in zip(
                        SERVICES, prices[13 + i :: 2], strict=True
                    )
                },
            }
        )
    return plans, dict(zip(("2A", "2B", "3A", "3B", "3C"), prices[:5], strict=True))


def build(cache):
    catalog = products(
        reviewed(
            cache,
            "plans.pdf",
            PRODUCTS,
            "2ae142c8459151464c363d476b673ea6cc28faa644688dfad0b9d872b9e75eb3",
        )
    )
    plans, examples = schedules(
        reviewed(
            cache,
            "guide.pdf",
            GUIDE,
            "1b1a8aaa70490ff1ec4531f1ecd4e06c5fa050b5e2898fb0f56fbdbf37c8a79a",
        )
    )
    index = json.loads((SITE / "data/MA.json").read_bytes())
    counties = {}
    for fips, (name, *_) in index.items():
        county = name.removesuffix(" County")
        # DOI page 5 and Health Connector 2027 carrier service area changes.
        counties[fips] = {
            "fallon": county in {"Middlesex", "Worcester", "Hampden"},
            "tufts": county != "Berkshire",
        }
    save(
        SITE / "standards/MA2027.json",
        {
            "counties": counties,
            "catalog": catalog,
            "products": PRODUCTS,
            "plans": plans,
            "examples": examples,
            "familySource": GUIDE + "#page=4",
        },
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
