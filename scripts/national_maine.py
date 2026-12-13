"""Maine Clear Choice designs, separate from county premium illustrations."""

import json
import re
import sys
from decimal import Decimal
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_sbc import fetch

CHART = "https://www.maine.gov/pfr/insurance/sites/maine.gov.pfr.insurance/files/inline-files/Clear%20Choice%20Final%20Plan%20Design%20Chart%20PY2027%20%2B%20CSR%20Plans.pdf"
RATES = "https://www.maineunitedhealth.com/2027-rates"

# Bureau of Insurance chart dated March 18, page 1. Only standard individual
# designs without the off-exchange flag. Do not extend copays to blank cells.
# Metal, deductible, max, office, therapy, specialist, urgent, hospital %, generic tiers 2/3.
DESIGNS = [
    ("Bronze", 7000, 10000, 45, 45, "50% after deductible", 60, 50, 30, 30),
    ("Bronze", 7500, 12000, 45, 45, "$80", 60, 50, 30, 30),
    ("Silver", 4500, 10000, 40, 40, "$60", 40, 30, 25, 25),
    ("Silver", 6000, 10000, 40, 40, "$60", 40, 30, 25, 25),
    ("Gold", 2000, 6000, 25, 30, "$50", 40, 30, 25, 25),
    ("Gold", 3000, 6000, 20, 30, "$50", 40, 30, 10, 25),
    ("Platinum", 1000, 4000, 20, 30, "$40", 25, 20, 0, 0),
]


def plans():
    for (
        metal,
        ded,
        limit,
        office,
        therapy,
        specialist,
        urgent,
        hospital,
        two,
        three,
    ) in DESIGNS:
        yield {
            "name": f"{metal} ${ded:,}",
            "source": CHART + "#page=1",
            "ded": [ded],
            "max": [limit],
            # Maine Rule 851, page 6. The individual thresholds remain in force.
            "family": {"ded": [[ded, 2 * ded]], "max": [[limit, 2 * limit]]},
            # 24-A §4320-A(3-A). Do not assume the HSA exception is waived.
            "creditOfficeCopays": metal != "Bronze",
            "freeVisits": {"Primary care": 1, "Behavioral health office visit": 1},
            "benefits": {
                "Primary care": f"${office}",
                "Behavioral health office visit": f"${office}",
                "Specialist": specialist,
                "Freestanding urgent care": f"${urgent}",
                "Physical therapy": f"${therapy}",
                "Chiropractic care": f"${therapy}",
                "Emergency room": f"{hospital}% after deductible",
                "Inpatient hospital services": f"{hospital}% after deductible",
                "Tier 2 generic drugs": f"${two}",
                "Tier 3 generic drugs": f"${three}",
                "Eligible preventive care": "No Charge",
            },
        }


def parse(raw, index):
    if (
        "All premiums as of November 8, 2026" not in raw
        or "single non-smoker age 40, sample ZIP" not in raw
        or '<th scope="col">Cheapest Bronze</th><th scope="col">Benchmark Silver</th><th scope="col">Cheapest Gold</th>'
        not in raw
    ):
        raise ValueError("Review Maine source date and rate columns")
    raw = raw.split('data-rates-table="county">', 1)[1].split("</table>", 1)[0]
    names = {row[0].removesuffix(" County"): fips for fips, row in index.items()}
    counties = {}
    for row in re.findall(r"<tr>(.*?)</tr>", raw, re.DOTALL):
        cells = [
            re.sub(r"<[^>]*>", "", cell).strip()
            for cell in re.findall(r"<td>(.*?)</td>", row, re.DOTALL)
        ]
        if not cells or cells[0] not in names:
            continue
        county, bronze, silver, gold = cells
        price, carrier = re.fullmatch(r"(\$[\d,.]+) \(([^)]+)\)", bronze).groups()
        amounts = []
        for value in (price, silver, gold):
            if not re.fullmatch(r"\$[\d,]+\.\d\d", value):
                raise ValueError(value)
            amounts.append(int(Decimal(value[1:].replace(",", "")) * 100))
        fips = names[county]
        if (
            fips in counties
            or min(amounts) <= 0
            or carrier not in {"Anthem", "Harvard Pilgrim"}
        ):
            raise ValueError(county)
        counties[fips] = {"prices": amounts, "carrier": carrier}
    if counties.keys() != index.keys() or len(counties) != 16:
        raise ValueError("Review Maine sample ZIP coverage")
    return counties


def build(cache):
    raw = fetch(cache / "rates.html", RATES).read_text()
    index = json.loads((SITE / "data/ME.json").read_bytes())
    save(
        SITE / "standards/ME2027.json",
        {
            "source": RATES,
            "counties": parse(raw, index),
            "plans": list(plans()),
            # Page 2 gives thresholds and coinsurance only.
            "silver": [
                [73, 3600, 8500, 30],
                [73, 4500, 8000, 30],
                [87, 800, 2500, 30],
                [87, 1000, 2300, 30],
                [94, 400, 1300, 25],
                [94, 500, 1200, 25],
            ],
            "chart": CHART,
            "familySource": "https://www.maine.gov/pfr/insurance/sites/maine.gov.pfr.insurance/files/inline-files/851-clear-choice-design-for-individual-and-small-group-health-plans.pdf#page=6",
            "officeSource": "https://legislature.maine.gov/statutes/24-A/title24-Asec4320-A.html",
        },
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
