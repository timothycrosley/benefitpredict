"""CareFirst's 2027 Northern Virginia in-network comparison and published rates."""

import hashlib
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_dc import fee, schedule
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_dc import fee, schedule
    from national_sbc import fetch

GUIDE = "https://individual.carefirst.com/carefirst-resources/pdf/consumer-health-insurance-plans-2027-va-amv.pdf"
CHART = "https://individual.carefirst.com/carefirst-resources/pdf/benefits-comparison-chart-va-2027-cds1219.pdf"

# Reviewed chart pages 1–2. Rate column (zero-based across both pages),
# name, medical deductible, drug deductible, limit, then office PCP,
# specialist, urgent, ER, lab, x-ray, scan, generic, preferred, nonpreferred,
# surgery physician and ASC. d means after deductible.
DESIGNS = [
    (
        2,
        "Standard Bronze 7500",
        7500,
        0,
        10500,
        [
            50,
            100,
            75,
            "50%d",
            "50%d",
            "50%d",
            "50%d",
            25,
            "50d",
            "100d",
            "50%d",
            "50%d",
        ],
    ),
    (
        1,
        "Referral Bronze 8250",
        8250,
        0,
        12000,
        [
            55,
            "65d",
            85,
            "40%d",
            "40%d",
            "40%d",
            "40%d",
            25,
            "40%d",
            "40%d",
            "40%d",
            "40%d",
        ],
    ),
    (
        3,
        "HSA Silver 3700",
        3700,
        0,
        7750,
        [
            "30d",
            "40d",
            "60d",
            "300d",
            "25d",
            "55d",
            "250d",
            "10d",
            "50d",
            "70d",
            "40d",
            "300d",
        ],
    ),
    (
        5,
        "Standard Silver 6000",
        6000,
        0,
        8900,
        [40, 80, 60, "40%d", "40%d", "40%d", "40%d", 20, 40, "80d", "40%d", "40%d"],
    ),
    (
        7,
        "Gold 1750",
        1750,
        150,
        8550,
        [0, 40, 50, "300d", "15d", "65d", "250d", 10, "50d", "70d", "40d", "300d"],
    ),
    (
        9,
        "Standard Gold 2000",
        2000,
        0,
        8200,
        [30, 60, 45, "25%d", "25%d", "25%d", "25%d", 15, 30, 60, "25%d", "25%d"],
    ),
    (11, "Gold 0", 0, 0, 10000, [30, 65, 80, 500, 30, 65, 250, 15, 50, 75, 65, 300]),
    (0, "Young Adult 12000", 12000, 0, 12000, ["0d"] * 12),
]


def read_rates(text):
    columns = []
    for page in text.split("\f"):
        if "2027 Northern Virginia Rates" not in page:
            continue
        rows = []
        for line in page.splitlines():
            cells = line.split()
            if len(cells) != 7 or not cells[1].startswith("$"):
                continue
            if not all(re.fullmatch(r"\$[\d,]+\.\d\d", s) for s in cells[1:]):
                raise ValueError(line)
            rows.append((cells[0], [int(re.sub(r"\D", "", s)) for s in cells[1:]]))
        if [r[0] for r in rows] != ["0-14", *map(str, range(15, 65)), "65+**"] or rows[
            -1
        ][1] != rows[-2][1]:
            raise ValueError("Review Virginia age ranges")
        columns.extend(list(c) for c in zip(*(r[1] for r in rows[:-1]), strict=True))
    if len(columns) != 12:
        raise ValueError("Review CareFirst Virginia rate columns")
    return columns


def build(cache):
    for name, url, digest in [
        (
            "chart",
            CHART,
            "8d6971b569a490a59e59845860d1fcec79541f08223e4c8bfa082ab3a1495b1c",
        ),
        (
            "care",
            GUIDE,
            "d944fc39f2d12f16a87e02b791f9060f192cc3f789ebca4e373c92d3ddc18aa1",
        ),
    ]:
        path = fetch(cache / (name + ".pdf"), url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review updated CareFirst Virginia document " + url)
    rates = read_rates(
        subprocess.check_output(
            ["pdftotext", "-layout", cache / "care.pdf", "-"], text=True
        )
    )
    plans = []
    bands = {}
    for col, name, ded, rx, limit, prices in DESIGNS:
        for offset in range(2 if col in (3, 5, 7, 9) else 1):
            network = "BluePreferred PPO" if offset else "BlueChoice HMO"
            p = schedule(ded, rx, limit, limit * 2, prices[:9])
            brand, physician, facility = prices[9:]
            p["benefits"].update(
                {
                    "Non-preferred brand drugs": fee(brand),
                    "Outpatient surgery physician": fee(physician),
                    "Ambulatory surgery center": fee(facility),
                }
            )
            p.update(
                name=network + " " + name,
                network=network,
                source=CHART + ("#page=1" if 1 <= col <= 5 else "#page=2"),
            )
            if rx:
                p["perPersonDrugDeductible"] = True
            if col in (1, 3, 7, 11):
                p["virtualConnect"] = {
                    service: fee("0d" if col == 3 else 0)
                    for service in ("Primary care", "Outpatient mental health")
                }
            if col == 0:
                p.update(
                    catastrophic=True,
                    sharedVisits=True,
                    freeVisits={"Primary care": 3, "Outpatient mental health": 3},
                )

            # Silver rates differ on the marketplace. Never ship these columns.
            if "Silver" not in name:
                p["column"] = col + offset
                bands[col + offset] = rates[col + offset]
            plans.append(p)
    save(
        SITE / "standards/VA2027.json",
        {
            "plans": plans,
            "bands": bands,
            "guide": GUIDE + "#page=18",
            "familySource": CHART,
        },
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
