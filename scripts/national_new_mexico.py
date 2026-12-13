"""Build the on-demand BCBSNM comparison from reviewed on-exchange SBCs."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_nm_retail import build_retail
    from .national_presbyterian import supplement
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_nm_retail import build_retail
    from national_presbyterian import supplement
    from national_sbc import fetch

INDEX = "https://www.bcbsnm.com/nm/documents/individual/summary-plan-nm-2027.pdf"
NETWORK = "https://www.bcbsnm.com/nm/documents/individual/brochure-nm-2027.pdf"
# SBC pages 2-4. Dollars waive deductible, d and percentages follow it.
# Diagnostics are freestanding. Retail cells are preferred/participating
# pharmacy costs. Clear Cost has one generic tier, repeated in both columns.
MEDICAL = [
    "Primary care",
    "Virtual primary care",
    "Specialist",
    "Lab tests",
    "Diagnostic X-ray",
    "MRI or CT scan",
    "Urgent care",
    "Behavioral health office visit",
    "Eligible preventive care",
]
DRUGS = [
    "Preferred generic drugs",
    "Non-preferred generic drugs",
    "Preferred brand drugs",
    "Non-preferred brand drugs",
    "Preferred specialty drugs",
    "Non-preferred specialty drugs",
]
# Product, office, video, specialist, lab, X-ray, imaging, urgent, Rx.
GOLD = "35 0 50 10 20 20% 50"
GOLD_RX = "20%/25% 35%/40% 45% 50%"
SILVER = "30% 30% 40% 35% 35% 35% 40%"
SILVER_RX = "20%/25% 25%/30% 30%/35% 35%/40% 45% 50%"
TURQ_RX = "0/5 10%/20% 20%/30% 35%/40% 45% 50%"
SCHEDULES = {
    3: ("Gold 205", GOLD, "0/10 10/20 " + GOLD_RX),
    7: ("Gold 205", GOLD, "0 10 " + GOLD_RX),
    9: ("Gold 705", GOLD, "10 20 " + GOLD_RX),
    13: ("Gold 705", "5 0 10 10 10 10% 10", "10 20 " + GOLD_RX),
    15: ("Clear Cost Gold", "20 0 60 60 60 60 60", "20 20 30 100d 75 190"),
    19: ("Clear Cost Gold", "15 0 30 30 30 30 30", "15 15 30 100d 50 125"),
    22: ("Silver 203", SILVER, SILVER_RX),
    25: ("Silver 203", SILVER, SILVER_RX),
    26: ("Silver 203", "10 0d 20% 10% 10% 10% 20%", TURQ_RX),
    27: ("Silver 203", "5 10% 10% 10% 10% 10% 10%", TURQ_RX),
    30: ("Silver 308", "70 0 80 20% 20% 10% 60", "0/10 10/20 50/70 20% 25% 30%"),
    33: ("Silver 308", "70 0 80 20% 20% 10% 60", "0/10 10/20 50/70 20% 25% 30%"),
    34: ("Silver 308", "5 0 25 5% 5% 5% 15", "0/5 5/10 10/20 20% 25% 30%"),
    35: ("Silver 308", "3 0 5 5% 5% 5% 5", "0/5 5/10 10/20 20% 25% 30%"),
    37: ("Clear Cost Silver", "50 0 100 100 100 100 100", "35 35 50 250d 100 250"),
    40: ("Clear Cost Silver", "50 0 100 100 100 100 100", "35 35 50 225d 96 240"),
    41: ("Clear Cost Silver", "10 0 20 20 20 20 20", "10 10 20 55d 25 65"),
    42: ("Clear Cost Silver", "0 0 5 5 5 5 5", "0 0 3 15 10 25"),
    45: ("Bronze 201", "40 0 160 75 150 50% 80", "10/20 20/30 30%/35% 35%/40% 45% 50%"),
    49: ("Bronze 603", "45 0 50% 40% 40% 40% 50%", SILVER_RX),
}
VARIANTS = {
    "01": "Base",
    "04": "Silver 73",
    "90": "Turquoise 3",
    "95": "Turquoise 2",
    "99": "Turquoise 1",
}


def rule(cell):
    value = cell.removesuffix("d")
    price = (
        "No Charge" if value == "0" else value if value.endswith("%") else "$" + value
    )
    return price + (" after deductible" if cell.endswith(("d", "%")) else "")


def plan(raw, source, row):
    name, medical, rx = SCHEDULES[row]
    first = raw.split("\f")[0]
    code = re.search(r"75605NM039\d{4}-\d\d", first)[0]
    variant = VARIANTS[code[-2:]]
    pairs = [
        [int(n.replace(",", "")) for n in pair]
        for pair in re.findall(r"\$([\d,]+) Individual / \$([\d,]+) Family", first)
    ]
    if code.endswith("-99") and re.search(r"overall\s+\$0\s+See", first):
        pairs.insert(0, [0, 0])
    elif "individual deductible until" not in first:
        raise ValueError(code)
    if (
        len(pairs) != 2
        or "01/01/2027" not in first
        or any(y != 2 * x for x, y in pairs)
    ):
        raise ValueError(code)
    ded, maximum = pairs
    benefits = dict(zip(MEDICAL, map(rule, medical.split() + ["0", "0"]), strict=True))
    preferred = {}
    for service, cell in zip(DRUGS, rx.split(), strict=True):
        costs = cell.split("/")
        benefits[service] = rule(costs[-1])
        preferred[service] = rule(costs[0])
    return {
        "id": code,
        "name": name if name.startswith("Clear") else "Blue Community " + name,
        "variant": variant,
        "source": source,
        "ded": [ded[0]],
        "max": [maximum[0]],
        "family": {"ded": [ded], "max": [maximum]},
        "benefits": benefits,
        "preferred": preferred,
    }


def build(cache):
    sources = json.loads(
        Path(__file__).with_name("national_new_mexico_sources.json").read_text()
    )

    def verified(key, url):
        path = fetch(cache / key, url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != sources[key]:
            raise ValueError(f"Review changed BCBSNM document {key}")
        return path

    index = verified("blue.pdf", INDEX)
    verified("brochure.pdf", NETWORK)
    links = subprocess.check_output(["pdfinfo", "-url", str(index)], text=True)
    urls = re.findall(
        r"https://www\.bcbsnm\.com/nm/documents/individual/sbc/2027/sbc-[a-z0-9]+-nm-2027\.pdf",
        links,
    )
    if len(urls) != 51:
        raise ValueError("Review New Mexico SBC links")
    plans = []
    for row in SCHEDULES:
        url = urls[row - 1]
        path = verified(f"sbc/{row}.pdf", url)
        raw = subprocess.check_output(
            ["pdftotext", "-layout", str(path), "-"], text=True
        )
        product = plan(raw, url, row)
        if (
            "rx27/5T" if product["name"].startswith("Clear Cost") else "rx27/6T"
        ) not in raw:
            raise ValueError(url)
        plans.append(product)
    index = json.loads((SITE / "data/NM.json").read_bytes())
    if len(index) != 33 or len({p["id"] for p in plans}) != 20:
        raise ValueError("Review BCBSNM coverage")
    build_retail(cache / "hcsc", plans)
    save(
        SITE / "standards/NM2027.json",
        {
            "familySource": INDEX,
            "network": NETWORK,
            "counties": dict.fromkeys(index, True),
            "plans": plans,
            "presbyterian": supplement(
                cache / "phs", index, MEDICAL, DRUGS, VARIANTS, rule
            ),
        },
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
