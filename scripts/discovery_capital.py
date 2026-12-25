"""Cross-check Capital Advantage 2027 eligibility and HIOS-specific plan links."""

import argparse
import html
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from scripts.discovery_ky import digest, require

FILING = "https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/caac-rate-change-decision-indv-mkt.pdf"
SHA = "e5be17ed805b73472f63814fbaadd3304a070df553bb94da468d4729b495e93f"
SOURCES = {
    "compare.json": (
        "https://www.capbluecross.com/wps/wcm/connect/prod_nws.capblue.com29556/cap-technical/cap-script-applications/ia%20compare%20tool?SRV=cmpnt&__SPNS__=ns_Z7_MAI21141LGVF00Q73I65DO24O0_&cmpntname=json%2F2027%2FplansDetails.json&source=content",
        "3aee7031eddfa6f54d405736d0ec3796b06110639800121107a8ac6564e78001",
    ),
    "manual.html": (
        "https://www.capbluecross.com/wps/portal/cap/provider/provider-hub/provider-manual/provider-manual",
        "0d09f05880fb064e3c28268eb8586ea2165be4bfcacf528114c68876c09e2fd9",
    ),
    "plans.html": (
        "https://www.capbluecross.com/wps/portal/cap/home/shop/individual/plan-documents",
        "0b302dac3341a23281575c604949674fd9dcb7f7043e450235482b0e5daed462",
    ),
}
PAIRS = {
    "PPO": (
        "Available in all Capital counties except Lancaster",
        "All (excluding Lancaster)",
        (),
    ),
    "Advance PPO": ("Available in Lancaster county", "Lancaster", ("Lancaster",)),
    "Advantage PPO": (
        "Available in Cumberland, Dauphin and Perry counties",
        "Cumberland, Perry, Dauphin",
        ("Cumberland", "Dauphin", "Perry"),
    ),
    "Convenience PPO": (
        "Adams, Franklin, Lebanon, Lehigh, Northampton, and  York",
        "Adams, Franklin, Lebanon, York,",
        ("Adams", "Franklin", "Lebanon", "Lehigh", "Northampton", "York"),
    ),
}
LANCASTER = "42071"
HELD = {
    "45127PA002" + k for k in ("0008", "0013", "0020", "0026", "0028", "0031", "0046")
}


def support(name, details, printed, all_counties, lookup):
    category = details["productType"]
    available, expected, area = PAIRS[category]
    require(available == details["county"] and expected in printed, "County mismatch")
    selected = {lookup[k] for k in area} if area else set(all_counties) - {LANCASTER}
    require(selected <= all_counties, "Unexpected county")
    expected_code = {
        "PPO": "BCDPPOI" if name == "Gold Simple PPO 0/0/30" else "PPO",
        "Advance PPO": "IPPA",
        "Advantage PPO": "IPCA",
        "Convenience PPO": "IPPC",
    }[category]
    docs = {row["docName"]: row["docurl"] for row in details["PlanDocuments"]}
    params = parse_qs(urlsplit(docs["MyCare Finder"]).query)
    require(
        params["productCode"] == [expected_code] and params["brandCode"] == ["CAPBC"],
        "Directory changed",
    )
    require(
        all(
            urlsplit(docs[k]).hostname == "capitalbluecross.widen.net"
            for k in (
                "Summary of benefits and coverage",
                "Highlight sheet",
                "Benefit contract",
            )
        ),
        "Check document domain",
    )
    return {
        "name": name,
        "network": category,
        "directory": expected_code,
        "fips": sorted(selected),
        "tiered": category != "PPO",
        "documents": docs,
    }


def validate(filing, folder):
    require(digest(filing) == SHA, "Changed filing")
    for k, (_, sha) in SOURCES.items():
        require(digest(folder / k) == sha, "Changed " + k)
    text = subprocess.check_output(
        ["pdftotext", "-layout", filing, "-"], text=True
    ).split("\f")
    require("CABC-134923249" in text[0], "Filing number")
    page = text[49]
    lines = [" ".join(row.split()) for row in page.splitlines() if "45127PA" in row]
    require(len(lines) == 48, "Review Exhibit")
    plans = json.loads((folder / "compare.json").read_bytes())["plans"]
    products = {
        p["planName"]: p["PlanDetails"]
        for p in plans
        if p["PlanDetails"]["plantype"] == "medical"
        and p["PlanDetails"]["productType"] in PAIRS
    }
    require(len(products) == 48, "Changed PPO products")
    places = json.loads(Path("site/us/data/PA.json").read_bytes())
    lookup = {v[0].removesuffix(" County"): c for c, v in places.items()}
    baseline = defaultdict(set)
    titles = {}
    for path in Path("site/us/data/PA27").glob("*.json"):
        for r in json.loads(path.read_bytes())["plans"]:
            if r["id"].startswith("45127PA"):
                baseline[r["id"]].add(path.stem)
                require(
                    titles.setdefault(r["id"], r["name"]) == r["name"],
                    "Site title conflict",
                )
    all_counties = set.union(*baseline.values())
    require(
        len(all_counties) == 21 and lookup["Lancaster"] == LANCASTER,
        "Service region changed",
    )
    manual = " ".join(
        html.unescape(
            re.sub("<.*?>", " ", (folder / "manual.html").read_text())
        ).split()
    )
    for network in ("Advance PPO", "Capital Advantage PPO", "Convenience PPO"):
        snippet = manual.split(network + " Scope of Services Covered", 1)[1][:1650]
        require(
            "Choice 1 group includes selected" in snippet
            and "Choice 2 group includes the remaining participating" in snippet,
            "Review tier scope",
        )
    grouped = {"exchange": {}, "csr": {}, "off_only": {}}
    held = {}
    for line in lines:
        match = re.match(
            r"([0-9]+) (On|Off) Exchange (?:New|Existing) (45127PA002[0-9]{4})(0[01456]) ",
            line,
        )
        require(match, "Plan ID format")
        number, market, pid, variant = match.groups()
        (name,) = [k for k in products if k in line]
        details = products.pop(name)
        group = {"00": "off_only", "01": "exchange"}.get(variant, "csr")
        status = {"00": ["Off Pennie"], "01": ["On Pennie", "Off Pennie"]}.get(
            variant, ["On Pennie"]
        )
        require(
            details["Exchange"] == status and (market == "Off") == (variant == "00"),
            "Market mismatch",
        )
        record = support(name, details, line, all_counties, lookup)
        record.update(
            filing_page=50, filing_row=int(number), variant=variant, plan_id=pid
        )
        key = pid if variant == "01" else pid + "-" + variant
        require(key not in grouped[group], "Duplicate plan")
        if variant == "01":
            require(
                titles[pid] == name and set(record["fips"]) <= baseline[pid],
                "Baseline mismatch",
            )
            if unsupported := baseline[pid] - set(record["fips"]):
                held[pid] = sorted(unsupported)
        elif variant != "00":
            require(
                name.endswith({"04": "CSR73", "05": "CSR87", "06": "CSR94"}[variant]),
                "Different CSR",
            )
        grouped[group][key] = record
    require(
        not products
        and held == {pid: [LANCASTER] for pid in HELD}
        and [len(v) for v in grouped.values()] == [25, 12, 11],
        "Check differences",
    )
    require(
        all(
            grouped["exchange"][r["plan_id"]]["fips"] == r["fips"]
            for r in grouped["csr"].values()
        ),
        "CSR geography",
    )
    totals = Counter()
    for p in grouped["exchange"].values():
        totals[p["network"]] += len(p["fips"])
    require(sum(totals.values()) == 200, "Offering drift")
    return {
        "issuer": "45127",
        "state": "PA",
        "year": 2027,
        "reviewed": "2026-12-25",
        "filing": [FILING, SHA],
        "inputs": SOURCES,
        "pair_totals": totals,
        "exclusions_from_207": held,
        "prices_added": 0,
        **grouped,
    }


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("filing", type=Path)
    args.add_argument("folder", type=Path)
    print(json.dumps(validate(**vars(args.parse_args())), sort_keys=True, indent=2))
