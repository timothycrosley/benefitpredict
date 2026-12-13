"""Presbyterian 2027 on-exchange New Mexico schedules and published rates.

Select Individual & Family Plans, 2027, then the plan name on
https://www.phs.org/tools-resources/member/forms-and-documents
Only on-exchange SBCs. Verify links, columns and copays before changing hashes.
"""

import hashlib
import json
import re
import subprocess
from pathlib import Path

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

URL = "https://onbaseext.phs.org/PEL/DisplayDocument?ContentID=OB_0000000"
RATE_ID = "54974"
# Columns of rate sheet pages 1 and 2. None denotes off-exchange only.
PRODUCTS = [
    ("Gold Select $3,500", [51746, 51748]),
    ("Clear Cost Gold Select", [51780, 51781]),
    ("Gold $4,000", [51720, 51721]),
    ("Clear Cost Gold", [51767, 51768]),
    None,
    ("Silver Select $7,000", [51757, 51762, 51759, 51758]),
    None,
    None,
    ("Clear Cost Silver Select", [51785, 51791, 51787, 51786]),
    ("Clear Cost Silver", [51772, 51777, 51774, 51773]),
    ("Bronze $6,800", [51727]),
]
OTHER_COLUMNS = [2, 3, 6, 7, 9, 10]
# Primary, specialist, lab, X-ray, scan, urgent care. Then retail Rx tiers 1-5.
# Clear Cost uses one generic tier. Other plans have one specialty tier.
BENEFITS = {
    51746: "25 40 15 50 300 50 | 0 5 35 40% 50%",
    51748: "3 20 10 40 250 20 | 0 3 30 35% 45%",
    51720: "20 40 0 15 30% 40 | 0 10 40 30% 50%",
    51721: "10 20 14 30 20% 20 | 0 5 30 30% 50%",
    51727: "5 40% 40% 40% 40% 20 | 0d 40% 40% 40% 50%",
    51757: "40 95 55 120 30% 80 | 0 20 130 30% 50%",
    51762: "40 80 50 110 10% 80 | 0 20 120 10% 10%",
    51759: "5 15 5 15 10% 10 | 0 3 15 20% 45%",
    51758: "0 0 0 0 0 5 | 0 0 5 30% 45%",
    51767: "20 60 60 60 60 60 | 20 30 100d 75 190",
    51768: "15 30 30 30 30 30 | 15 30 100d 50 125",
    51772: "50 100 100 100 100 100 | 35 50 250d 100 250",
    51777: "50 100 100 100 100 100 | 35 50 225 96 240",
    51774: "10 20 20 20 20 20 | 10 20 55d 25 65",
    51773: "0 5 5 5 5 5 | 0 3 15 10 25",
}
for limited, standard in [
    (51780, 51767),
    (51781, 51768),
    (51785, 51772),
    (51787, 51774),
    (51786, 51773),
]:
    BENEFITS[limited] = BENEFITS[standard]
# The limited network SBC does not waive the tier 3 deductible.
BENEFITS[51791] = "50 100 100 100 100 100 | 35 50 225d 96 240"


def parse_rates(text):
    result = []
    for i, heading in enumerate(
        (
            "Areas 1: Bernalillo, Torrance, Sandoval, and Valencia counties",
            "Area 4: Santa Fe county",
            "Areas 2, 3 and 5: All other New Mexico counties",
        )
    ):
        page = text.split("\f")[i]
        if (
            heading not in page
            or "2027 Individual and Family Plan Monthly Rate Sheet" not in page
        ):
            raise ValueError("Review Presbyterian rating areas")
        columns = OTHER_COLUMNS if i == 2 else list(range(len(PRODUCTS)))
        rates = {col: [] for col in columns if PRODUCTS[col]}
        ages = []
        for row in page.splitlines():
            match = re.match(r"^\s*(0\s*-\s*14|\d{2}\+?)\s+\$", row)
            if not match:
                continue
            ages.append(match[1].replace(" ", ""))
            values = re.findall(r"\$([\d,]+\.\d\d)", row)
            for col, price in zip(columns, values, strict=True):
                if col in rates:
                    rates[col].append(int(price.replace(",", "").replace(".", "")))
        if ages != ["0-14", *map(str, range(15, 64)), "64+"] or any(
            min(band) <= 0 or sorted(band) != band for band in rates.values()
        ):
            raise ValueError("Review Presbyterian age rates")
        result.append(rates)
    return result


def supplement(cache, index, medical, drugs, variants, rule):
    digests = json.loads(
        Path(__file__).with_name("national_presbyterian_sources.json").read_bytes()
    )

    def read(doc):
        key = str(doc)
        link = URL + (RATE_ID if key == "rates" else key)
        path = fetch(cache / (key + ".pdf"), link)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digests[key]:
            raise ValueError(f"Review Presbyterian {key}")
        return link, subprocess.check_output(
            ["pdftotext", "-layout", str(path), "-"], text=True
        )

    source, table = read("rates")
    bands = parse_rates(table)
    areas = {
        fips: 0
        if row[0].removesuffix(" County")
        in {"Bernalillo", "Torrance", "Sandoval", "Valencia"}
        else 1
        if row[0] == "Santa Fe County"
        else 2
        for fips, row in index.items()
    }
    if [list(areas.values()).count(i) for i in range(3)] != [4, 1, 28]:
        raise ValueError("Check Presbyterian counties")
    plans = []
    for col, product in enumerate(PRODUCTS):
        if not product:
            continue
        name, docs = product
        for doc in docs:
            link, text = read(doc)
            urls = subprocess.check_output(
                ["pdfinfo", "-url", cache / f"{doc}.pdf"], text=True
            )
            formularies = set(
                re.findall(
                    r"https://client\.formularynavigator\.com/Search\.aspx\?siteCode=\d+",
                    urls,
                )
            )
            if len(formularies) != 1:
                raise ValueError(f"Review Presbyterian formulary for {doc}")
            first = text.split("\f")[0]
            code = re.search(r"57173NM\d{7}-\d\d", first)[0]
            costs = first.split("Important Questions")[1].split("Premiums,")[0]
            ded, fd, limit, fl = [
                int(n.replace(",", "")) for n in re.findall(r"\$\s*([\d,]+)", costs)
            ]
            if (
                "01/01/2027" not in first
                or not re.search(r"On[- ]\s*Exchange", first)
                or fd != ded * 2
                or fl != limit * 2
                or "each family member must meet their" not in costs
            ):
                raise ValueError(code)
            med, rx = [x.split() for x in BENEFITS[doc].split("|")]
            med.insert(1, "0")
            if "Clear Cost" in name:
                rx.insert(0, rx[0])
            else:
                rx.append(rx[-1])
            plans.append(
                {
                    "name": "Presbyterian " + name,
                    "id": code,
                    "variant": variants[code[-2:]],
                    "source": link,
                    "column": col,
                    "formulary": formularies.pop(),
                    "ded": [ded],
                    "max": [limit],
                    "family": {"ded": [[ded, fd]], "max": [[limit, fl]]},
                    "benefits": dict(
                        zip(
                            medical + drugs,
                            map(rule, med + ["0", "0"] + rx),
                            strict=True,
                        )
                    ),
                }
            )
    if len({p["id"] for p in plans}) != 21:
        raise ValueError("Review Presbyterian product IDs")
    return {"plans": plans, "bands": bands, "areas": areas, "source": source}
