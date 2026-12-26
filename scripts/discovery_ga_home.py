"""Offline source checks for the Georgia Marketplace limited Gold home benefit."""

import csv
import subprocess
from pathlib import Path

from scripts.discovery_rates import digest, require

PUF = Path(
    "/mnt/benefitpredict/raw/national-coverage/ga-access-o36ih2uv/plan-attributes"
)
BASE = Path("build/discovery-ga-home")
SBC = BASE / "Marketplace-2027-GA-StandardGeorgia-GoldLimited-Basic-sum"
EOC = BASE / "polmp-ga2027-evidence-of-coverage.pdf"
PINS = {
    PUF: "660976bbcc293f523ad4c9accaf076c8edfe32bcd6a5bf41b0691342e9336751",
    SBC: "da86bf3f88f924604a3c6e6daa19a15283c2ef15f7737d58fa59edac5b6430d0",
    EOC: "e8b571fc3ee8a5b4f7ee0d4f4a701a3a2197e90ae0c41b33ba662fc9c434a26d",
}
PLAN = "60224GA0010002"


def page(path, n):
    return " ".join(
        subprocess.check_output(
            ["pdftotext", "-layout", "-f", str(n), "-l", str(n), path, "-"],
            encoding="utf8",
        ).split()
    )


def run():
    for path, pin in PINS.items():
        require(digest(path) == pin, "Review revised source")
    with PUF.open(encoding="latin1", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["StandardComponentId"] == PLAN]
    require(
        len(rows) == 3
        and {r["PlanId"] for r in rows} == {PLAN + v for v in ("-01", "-02", "-03")},
        "Unexpected variants",
    )
    for r in rows:
        require(
            r["NetworkId"] == "GAN001"
            and r["ServiceAreaId"] == "GAS001"
            and r["PlanEffectiveDate"] == "2027-01-01"
            and r["PlanExpirationDate"] == "2027-12-31",
            "Product scope",
        )
    lcs = next(r for r in rows if r["PlanId"].endswith("-03"))
    first = page(SBC, 1)
    require(
        lcs["URLForSummaryofBenefitsCoverage"]
        == "https://www.caresource.com/documents/" + SBC.name
        and lcs["CSRVariationType"] == "Limited Cost Sharing Plan Variation"
        and lcs["PlanVariantMarketingName"] == "Core Gold HMO 1700 $20 LCS"
        and lcs["PlanVariantMarketingName"] in first
        and PLAN + "03" in first
        and "01/01/2027" in first
        and "12/31/2027" in first,
        "SBC identity",
    )
    row = (
        page(SBC, 5)
        .split("120 Combined Home Infusion", 1)[1]
        .split("Rehabilitation services", 1)[0]
    )
    require(
        all(
            t in row
            for t in (
                "25% Coinsurance after",
                "Home health care† $0 Copay Not covered",
                "deductible",
                "2 hours or less.",
            )
        ),
        "Home benefit columns",
    )
    for n, words in {
        32: ("A Facility, licensed", "approved in writing by the attending Physician"),
        66: (
            "in your residence",
            "confined to the home",
            "Outpatient basis",
            "Therapy Services",
            "(120) combined",
            "two (2) hours or less",
        ),
        67: (
            "Manipulation Therapy",
            "Physician charges billed by the Home Health Care Agency",
            "approved arrangements",
        ),
    }.items():
        text = page(EOC, n)
        require(all(t in text for t in words), f"Review EOC page {n}")
    print(PLAN + "-03", "2027 GA LCS home benefit only. No rate assignment.")


if __name__ == "__main__":
    run()
