"""Extract individual 2027 HCSC retail charges from the linked plan and CSR summaries."""

import hashlib
import json
import re
import sys
from pathlib import Path

import pdfplumber

if __package__:
    from .national_tiers import SITE, documents, fetch
else:
    from national_tiers import SITE, documents, fetch

ISSUERS = {"33602TX", "87571OK", "30751MT"}
AMOUNT = r"(?:NoCharge|\$\d+/prescription|\d+%coinsurance)"
CHARGE = re.compile(
    rf"(?:(?:Retail:)?(PreferredParticipating|Value)-({AMOUNT})Participating-)?"
    rf"({AMOUNT})(?:Mail:{AMOUNT})?(;deductibledoesnotapply|afterdeductible)?"
)


def schedule(rows, state):
    # A merged cell can span several rows, including across page headers.
    cells = [(r[1].replace(" ", ""), r[2].replace(" ", "")) for r in rows if len(r) > 2]
    start = next(
        i for i, (label, _) in enumerate(cells) if label.startswith("Genericdrugs")
    )
    while (
        start
        and not cells[start - 1][0]
        and not cells[start - 1][1].startswith(("Hospital:", "(Youwillpay"))
    ):
        start -= 1
    end = next(
        i
        for i, (label, _) in enumerate(cells)
        if i > start and label.startswith("Facility")
    )
    section = [
        (label, cost)
        for label, cost in cells[start:end]
        if label != "ServicesYouMayNeed"
        and not cost.endswith("Provider(Youwillpaytheleast)")
        and cost not in ("WhatYouWillPay", "(Youwillpaytheleast)")
    ]
    names = "".join(label for label, _ in section)
    costs = "".join(cost for _, cost in section)

    def pair(name):
        return name + "drugs(Preferred)" + name + "drugs(Non-Preferred)"

    if names == pair("Generic") + pair("Brand") + pair("Specialty"):
        count = 6
    elif names == "Genericdrugs" + pair("Brand") + "Specialtydrugs":
        count = 4
    else:
        raise ValueError(names)
    charges = []
    while costs:
        match = CHARGE.match(costs)
        if not match:
            raise ValueError(costs)
        network, preferred, ordinary, condition = match.groups()
        if network and network != (
            "Value" if state == "MT" else "PreferredParticipating"
        ):
            raise ValueError(network)

        def rule(amount, condition=condition):
            base = (
                amount.replace("/prescription", "")
                .replace("coinsurance", "")
                .replace("NoCharge", "No Charge")
            )
            return (
                base
                if condition == ";deductibledoesnotapply"
                else base + " after deductible"
            )

        charges.append([rule(ordinary), rule(preferred or ordinary)])
        costs = costs[match.end() :]
    if len(charges) != count:
        raise ValueError(charges)
    return charges


def extract(path, state):
    with pdfplumber.open(path) as pdf:
        header = pdf.pages[0].extract_text()
        if not all(date in header for date in ("01/01/2027", "12/31/2027")):
            raise ValueError(path)
        rows = [
            [" ".join((cell or "").split()) for cell in row]
            for page in pdf.pages[1:4]
            for table in page.extract_tables()
            for row in table
        ]
        limits = "".join(row[-1] for row in rows).replace(" ", "")
        insulin = {
            "TX": "insulinincludedinthedruglistwillnotexceed$25perprescriptionfora30-daysupply",
            "OK": "insulindrugwillnotexceed$30per30-daysupply",
            "MT": "insulindrugwillnotexceed$25copaymentfora30-daysupply",
        }
        if insulin[state] not in limits or "deductiblehasbeenmet" not in pdf.pages[
            1
        ].extract_text().replace(" ", ""):
            raise ValueError(f"Recheck insulin cap and deductible in {path}")
        return schedule(rows, state)


def build(cache):
    urls = documents(SITE, ISSUERS)
    for issuer in sorted(ISSUERS):
        state = issuer[-2:]
        result = {}
        for url in sorted(
            {
                url
                for pid, variants in urls.items()
                if pid.startswith(issuer)
                for url in variants.values()
            }
        ):
            path = cache / (hashlib.sha256(url.encode()).hexdigest()[:20] + ".pdf")
            fetch(path, url)
            result[url] = extract(path, state)
        (SITE / "rx" / "retail" / (state + "2027.json")).write_text(
            json.dumps({"hcsc": result}, separators=(",", ":")) + "\n"
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
