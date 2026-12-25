"""Reconcile retained Jefferson PA plan schedules with December carrier notices."""

import argparse
import csv
import html
import json
import re
from pathlib import Path

from scripts.discovery_ky import digest, require

SOURCES = {
    "transparency.html": (
        "https://www.jeffersonhealthplans.com/individuals-families/for-members/member-resources/transparency-in-coverage/",
        "6e03f48d503e32392bcc4e103c0044344ab9e424369343a86496fa13979dffc5",
    ),
    "broker.html": (
        "https://www.jeffersonhealthplans.com/brokers/individual-and-family-broker-resources/",
        "c3e43c90f330b5ed50c651aa4ee7049d350eb2bb6d85c5715d196dacd7457554",
    ),
    "directory.html": (
        "https://www.jeffersonhealthplans.com/providers/tools-and-resources/provider-directory/",
        "715bbc98ff62e3e97490d6b6067711d1695efcbbf70c2641615f5e29d279246e",
    ),
    "finder.html": (
        "https://www.jeffersonhealthplans.com/individuals-families/find-a-doctor/",
        "040de18d85563379ae086a0d93a7e194077a9327478fd82d8e00c577c089f2c8",
    ),
}
SCHEDULES = "f64a2a129d869779f891d2f895eca6b587d2997a01a9836443fb20f1f57c710b"
DIRECTORY = (
    "https://jhp.healthtrioconnect.com/public-app/consumer/provdir/entry.page?xsesschk="
)
ENDPOINTS = [
    "https://files-interop.jeffersonhealthplans.com/public/mrf/JHP_ACA_Medical_Index.json",
    "https://files-interop.jeffersonhealthplans.com/public/mrf/JHP_ACA_BH_Index.json",
    "https://files-interop.jeffersonhealthplans.com/public/mrf/JHP_ACA_Medical_InNetwork.json",
    "https://files-interop.jeffersonhealthplans.com/public/mrf/JHP_ACA_BH_InNetwork.json",
]
ISSUERS = {
    "19702PA001": ("PPO", "Partners Insurance Company, Inc.", "In-network PPO", "pic"),
    "93909PA001": ("HMO", "Health Partners Plans, Inc.", "Tier 1 Enhanced", "hpp"),
}
COUNTIES = [
    "42017",
    "42025",
    "42045",
    "42077",
    "42089",
    "42091",
    "42095",
    "42101",
    "42107",
]


def plan(r, hashes):
    kind, company, network, source = ISSUERS[r["id"][:10]]
    require(
        r["network"] == network and r["name"].endswith(" + " + kind),
        "Plan network differs",
    )
    url = r["links"]["Summary of benefits"]
    key = url.removeprefix(
        "https://www.jeffersonhealthplans.com/content/dam/jeffersonhealthplans/documents/sbc/2027/jefferson-health-plans-"
    ).removesuffix("-pa.pdf")
    require(
        key in hashes and key.endswith("-" + kind.lower() + "-on-exchange"),
        "Missing SBC identity",
    )
    rates = r["links"]["County rates"]
    require(
        "/plan-year-2027/individual-market/"
        + source
        + "-rate-change-decision-indv-mkt.pdf#page="
        in rates,
        "Unexpected filing",
    )
    return {
        "name": r["name"],
        "network": network,
        "issuer": company,
        "sbc": [url, hashes[key]],
        "filing": rates,
        "fips": [],
    }


def review(folder):
    texts = {}
    for file, (_, sha) in SOURCES.items():
        p = folder / file
        require(digest(p) == sha, "Source changed " + file)
        src = p.read_text()
        if file == "transparency.html":
            require(all(link in src for link in ENDPOINTS), "Disclosure links changed")
        if file in ("broker.html", "directory.html"):
            require(DIRECTORY in html.unescape(src), "Directory moved")
        texts[file] = " ".join(html.unescape(re.sub("<[^>]*>", " ", src)).split())
    for kind, company, _, _ in ISSUERS.values():
        require(
            kind + " plans are offered by " + company in texts["finder.html"],
            "Legal identity changed",
        )
    require(
        "Tier 1 provider for HMO plans and an in-network provider for PPO plans"
        in texts["finder.html"]
        and "Pennie.com does not always accurately reflect our network"
        in texts["broker.html"],
        "Changed directory guidance",
    )
    require(
        "St. Luke’s Grand View Hospital/Health System" in texts["directory.html"]
        and "Doylestown Hospital" in texts["directory.html"]
        and texts["directory.html"].count("end after December 31, 2026") >= 2,
        "Check 2027 exits",
    )
    for name in ("medical-index.json", "bh-index.json"):
        require((folder / name).stat().st_size == 0, "Re-evaluate new index data")
    source = Path("scripts/national_jefferson.csv")
    require(digest(source) == SCHEDULES, "Revalidate plan schedule hashes")
    with source.open() as f:
        hashes = {x["schedule"]: x["sha256"] for x in csv.DictReader(f)}
    plans = {}
    for p in sorted(Path("site/us/data/PA27").glob("*.json")):
        for row in json.loads(p.read_bytes())["plans"]:
            pid = row["id"]
            if pid[:10] not in ISSUERS:
                continue
            details = plan(row, hashes)
            entry = plans.setdefault(pid, details)
            require(
                {**entry, "fips": []} == details and p.stem not in entry["fips"],
                "County data mismatch",
            )
            entry["fips"].append(p.stem)
    require(
        all(sum(pid.startswith(prefix) for pid in plans) == 8 for prefix in ISSUERS)
        and all(r["fips"] == COUNTIES for r in plans.values())
        and len({r["sbc"][1] for r in plans.values()}) == 16,
        "Review plan roster",
    )
    return {
        "state": "PA",
        "year": 2027,
        "reviewed": "2026-12-25",
        "plans": plans,
        "existing_listings": 144,
        "sources": SOURCES,
        "schedule_sha256": SCHEDULES,
        "directory": DIRECTORY,
        "individual_exits_after_2026": [
            "St. Luke’s Grand View Hospital/Health System",
            "Doylestown Hospital",
        ],
        "disclosure": ENDPOINTS,
        "observation": "Zero-length medical and BH indexes. All four endpoints advertised zero-length bodies. No rate or provider assignments.",
        "new_rates": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(review(parser.parse_args().folder), indent=2, sort_keys=True))
