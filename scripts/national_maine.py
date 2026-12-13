"""Maine Clear Choice designs, separate from county premium illustrations."""

import hashlib
import json
import re
import subprocess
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


# State design chart p. 2 in pairs ($4500 and $6000 base designs).
SILVER = [
    [73, 3600, 8500, 30],
    [73, 4500, 8000, 30],
    [87, 800, 2500, 30],
    [87, 1000, 2300, 30],
    [94, 400, 1300, 25],
    [94, 500, 1200, 25],
]

# Harvard Pilgrim 2027 on-exchange summaries, pp. 1–4. Columns give
# document IDs for HMO, Maine's Choice Plus (preferred providers only)
# and National Access, followed by the two office/specialist schedules.
# National Access uses HMO office copays but can differ for other care.
DOCUMENTS = [
    ((47096, 47136, 47176), (35, 60), (30, 60)),
    ((47216, 47256, None), (40, 60), (40, 60)),
    ((47101, 47141, 47181), (25, 40), (20, 60)),
    ((47221, 47261, None), (25, 45), (25, 45)),
    ((47106, 47146, 47186), (15, 30), (15, 30)),
    ((47226, 47266, None), (10, 20), (10, 15)),
]
STANDARD = [
    ("Gold", 2000, 6000, 30, (46976, None, None), 25, 50),
    ("Gold", 3000, 6000, 30, (47006, 47031, 47056), 20, 50),
    ("Silver", 4500, 10000, 30, (47081, 47121, 47161), 40, 60),
    ("Silver", 6000, 10000, 30, (47201, 47241, None), 40, 60),
    ("HSA Bronze", 7500, 12000, 50, (47291, 47316, 47341), 45, 80),
]


def schedules():
    for i, ((level, ded, limit, percent), docs) in enumerate(
        zip(SILVER, DOCUMENTS, strict=True)
    ):
        ids, regular, preferred = docs
        yield (
            level,
            "Silver",
            ded,
            limit,
            percent,
            ids,
            regular,
            preferred,
            bool(i % 2),
        )
    for metal, ded, limit, percent, ids, office, specialist in STANDARD:
        pair = (office, specialist)
        yield (
            "standard",
            metal,
            ded,
            limit,
            percent,
            ids,
            pair,
            pair,
            ded in (3000, 6000),
        )


def harvard(cache):
    hashes = json.loads(
        Path(__file__).with_name("national_maine_sources.json").read_bytes()
    )
    for (
        level,
        metal,
        ded,
        limit,
        percent,
        ids,
        regular,
        preferred,
        capped,
    ) in schedules():
        for network, doc in zip(
            ("HMO", "Maine's Choice Plus HMO", "National Access"), ids, strict=True
        ):
            if not doc:
                continue
            plus = network == "Maine's Choice Plus HMO"
            office, specialist = preferred if plus else regular
            bronze = metal == "HSA Bronze"
            national_bronze = bronze and network == "National Access"
            url = f"https://www.harvardpilgrim.org/plan-document/{doc}/sbc?effective_date=2027-01-01"
            path = fetch(cache / f"{doc}.pdf", url)
            text = " ".join(
                subprocess.check_output(
                    ["pdftotext", "-layout", path, "-"], text=True
                ).split()
            )
            name = f"Clear Choice {network} {metal} {ded}"
            if level != "standard":
                name += f" CSR {level}"
            if hashlib.sha256(text.encode()).hexdigest() != hashes[str(doc)] or not all(
                x in text
                for x in (
                    name,
                    f"${ded:,} member/ ${2 * ded:,} family",
                    f"${limit:,} member/ ${2 * limit:,} family",
                    f"Level 1: ${office} copay/visit",
                    f"Level 2: ${specialist} copay/visit",
                    f"Emergency room care {percent}% coinsurance",
                )
            ):
                raise ValueError(f"Review updated Maine benefits in {url}")
            coins = f"{percent}% after deductible"
            copay = f"${office}"
            drug_ded = "" if ded == 3000 else " after deductible"
            plan = {
                "name": name,
                "variant": str(level),
                "source": url,
                "plus": bool(plus),
                "ded": [ded],
                "max": [limit],
                "family": {"ded": [[ded, 2 * ded]], "max": [[limit, 2 * limit]]},
                "creditOfficeCopays": not bronze,
                "freeVisits": {"Primary care": 1, "Behavioral health office visit": 1},
                "limits": {
                    "Physical therapy": {"quantity": 60, "unit": "Visit(s) per Year"}
                },
                "benefits": {
                    "Primary care": copay,
                    "Behavioral health office visit": copay,
                    "Level 1 specialist": copay,
                    "Level 2 specialist": f"${specialist}",
                    "Freestanding urgent care": ("$60" if bronze else "$40")
                    if level == "standard"
                    else copay,
                    "Physical therapy": "$30" if metal == "Gold" else copay,
                    "Emergency room": coins,
                    "Inpatient hospital services": coins,
                    "Freestanding lab tests": coins
                    if national_bronze
                    else "$15"
                    if level == 94
                    else "$25",
                    "Freestanding CT, PET or MRI": coins
                    if national_bronze
                    else "$150"
                    if level == 94
                    else "$250",
                    "Hospital lab tests": coins,
                    "Hospital CT, PET or MRI": coins,
                    "X-rays": coins,
                    "Independent outpatient surgery facility": coins
                    if national_bronze
                    else "$150"
                    if level == 94
                    else "$300",
                    "Hospital outpatient surgery facility": coins,
                    "Tier 1 generic drugs": "$30"
                    if national_bronze
                    else "$10"
                    if bronze or ded == 3000
                    else "$5",
                    "Tier 2 generic drugs": "$30" if bronze else "$25",
                    "Tier 3 preferred brand drugs": "$50 after deductible"
                    if bronze
                    else "$50",
                    "Tier 4 drugs": "30% up to $300" + drug_ded
                    if capped
                    else "$80 after deductible"
                    if ded == 2000
                    else "$100 after deductible",
                    "Tier 5 specialty drugs": "50% up to $600" + drug_ded
                    if capped
                    else "$250 after deductible",
                    "Eligible preventive care": "No Charge",
                },
            }

            check_retail(text, plan)
            yield plan


def check_retail(text, plan):
    # The Gold 3000 waiver and Bronze deductible start on different tiers.
    for service, rule in plan["benefits"].items():
        if not service.startswith("Tier "):
            continue
        tier = service.split()[1]
        row = text.partition(f"30-day Retail Tier {tier}: ")[2].partition(
            "90-day Mail"
        )[0]
        waived = "deductible does not apply" in row
        if (
            not row.startswith(rule.split()[0] + " ")
            or waived == rule.endswith("after deductible")
            or ("up to" in rule and rule.split(" up to ")[1].split()[0] not in row)
        ):
            raise ValueError(f"Review {service} in {plan['source']}")


def build(cache):
    raw = fetch(cache / "rates.html", RATES).read_text()
    index = json.loads((SITE / "data/ME.json").read_bytes())
    save(
        SITE / "standards/ME2027.json",
        {
            "source": RATES,
            "counties": parse(raw, index),
            "plans": list(plans()),
            "silver": SILVER,
            "harvard": list(harvard(cache)),
            "chart": CHART,
            "familySource": "https://www.maine.gov/pfr/insurance/sites/maine.gov.pfr.insurance/files/inline-files/851-clear-choice-design-for-individual-and-small-group-health-plans.pdf#page=6",
            "officeSource": "https://legislature.maine.gov/statutes/24-A/title24-Asec4320-A.html",
        },
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
