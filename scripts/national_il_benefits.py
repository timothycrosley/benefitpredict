"""Build Illinois 2027 exchange schedules from reviewed BCBSIL plan summaries."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_hcsc import FOUR, SIX
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_hcsc import FOUR, SIX
    from national_sbc import fetch

ROOT = "https://www.bcbsil.com/il/documents/individual/"
INDEX = ROOT + "summary-plan-il-2027.pdf"
GUIDE = ROOT + "brochure-il-2027.pdf"
# Table order, pages 2–4. Dollars before the deductible unless marked d.
# Percentages after the deductible. A colon separates ordinary and preferred.
SERVICES = (
    "Primary care",
    "Specialist",
    "Lab tests",
    "Diagnostic X-ray",
    "MRI or CT scan",
    "Outpatient surgery facility",
    "Outpatient surgery physician",
    "Emergency room",
    "Emergency ambulance",
    "Urgent care",
    "Hospital facility",
    "Hospital physician",
    "Mental health office visit",
)
VERSIONS = {"s": "Base", "4": "Silver 73", "5": "Silver 87", "6": "Silver 94"}
REVIEW = json.loads(Path(__file__).with_suffix(".json").read_bytes())


def verify(path, url, digest):
    fetch(path, url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Review new Illinois benefit document {url}")
    return subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)


def charge(value, ded):
    if not re.fullmatch(r"\d+(?:%|d)?", value):
        raise ValueError(value)
    price = value.removesuffix("d")
    rule = (
        price if price.endswith("%") else "No Charge" if price == "0" else "$" + price
    )
    return rule + (" after deductible" if ded and value.endswith(("%", "d")) else "")


def plan(cache, url, code):
    digest, values = REVIEW[code]
    summary = verify(cache / url.split("/")[-1], url, digest)
    text = summary.split("\f")[0]
    if "01/01/2027" not in text or "12/31/2027" not in text:
        raise ValueError(url)
    name = " ".join(
        text.split("Reserve Company:")[1]
        .split("The Summary of Benefits")[0]
        .replace("℠", "")
        .split()
    )
    limits = [
        int(n.replace(",", ""))
        for n in re.findall(
            r"(?:Individual|Family):\s*Participating\s*\$([0-9,]+)", text
        )
    ]
    if len(limits) == 2 and re.search(r"\$0\s+See the Common Medical Events", text):
        limits = [0, 0] + limits
    ded, shared, maximum, cap = limits
    prices = values.split()
    drugs = FOUR if len(prices) == len(SERVICES) + 4 else SIX
    key = ("rx27-" if code.endswith("bce") else "rx27h-") + str(len(drugs)) + "T"
    if "www.bcbsil.com/" + key.replace("-", "/") not in summary:
        raise ValueError(f"Recheck drug list in {url}")
    benefits = {}
    preferred = {}
    for service, pair in zip(SERVICES + drugs, prices, strict=True):
        standard, _, lower = pair.partition(":")
        benefits[service] = charge(standard, ded)
        if lower:
            preferred[service] = charge(lower, ded)
    product = {
        "id": code,
        "name": name,
        "source": url,
        "network": code[6:],
        "drugList": key,
        "variant": VERSIONS[code[2]],
        "ded": [ded],
        "max": [maximum],
        "family": {"ded": [[ded, shared]], "max": [[maximum, cap]]},
        "benefits": benefits,
    }
    if preferred:
        product["preferred"] = preferred
    if code.startswith("c"):
        product["firstPrimaryCopay"] = 20
    return product


def build(cache):
    verify(
        cache / "index.pdf",
        INDEX,
        "37ee19d3561e50a47396b50d814ee4a652f2393e058cf8e293f650b00ce53204",
    )
    verify(
        cache / "brochure.pdf",
        GUIDE,
        "e8f5eb507e5711d24fd38b8a613957515d42424acac6bf4447402393de152bff",
    )
    links = subprocess.check_output(["pdfinfo", "-url", cache / "index.pdf"], text=True)
    urls = {
        m[2]: m[1]
        for m in re.finditer(
            "("
            + re.escape(ROOT)
            + r"sbc/2027/sbc-([a-z]{2}[s456][a-z0-9]{6})iilp-il-2027\.pdf)",
            links,
        )
    }
    if urls.keys() != REVIEW.keys():
        raise ValueError("Recheck exchange and CSR links")
    # Two summaries omit the preferred/ordinary labels on the first retail tier.
    for tier, digest in [
        ("5", "f9246863b47781b85c90e602bf2aefa6fb6645173f3372170debdaf4384a21b0"),
        ("6", "753a1264671066b16637c24df2e7a7745c24d08fa236ee870d8968dfc54e5bf1"),
    ]:
        booklet = ROOT + f"bb/2027/bb_sp{tier}b44bceiilp_il_2027.pdf"
        text = verify(cache / f"book{tier}.pdf", booklet, digest)
        if "Tier 1 $0 per prescription $10 per prescription" not in " ".join(
            text.split()
        ):
            raise ValueError(booklet)
    plans = [plan(cache, url, code) for code, url in urls.items()]
    counties = {
        fips: {
            "pos": name
            in {
                "Cook County",
                "DuPage County",
                "Kane County",
                "Kankakee County",
                "Will County",
            }
        }
        for fips, (name, *_) in json.loads((SITE / "data/IL.json").read_bytes()).items()
    }
    if sum(row["pos"] for row in counties.values()) != 5:
        raise ValueError("Recheck MyBlue Plus counties")
    save(
        SITE / "standards/IL2027.json",
        {"counties": counties, "plans": plans, "familySource": INDEX, "network": GUIDE},
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
