"""Offline reconciliation of unresolved Sentara identifiers. No quote requests."""

import csv
import json
from collections import Counter

from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT

REPORT = ROOT / "reports/national-coordination/discovery"
STATE = REPORT / "rbis-areas-v1-d03wgqdy"
ROUTES = REPORT / "va-routes-v2-16wo1m8s"
INPUT = {
    STATE
    / "plans.csv": "571da8641c195d69f910c55c9d04ba8c1977c40a31cc4e080aa7dc355a5e5901",
    STATE
    / "offerings.csv": "90b98fa6225bbe402bb98dbb3a9d3f55a5ce408c5e44e9546b95512a03385962",
    ROUTES
    / "manifest.json": "0fceb8d87174cc1b30e22fbeb57fa3e985bdaae6e463aa485deb715f5388c878",
    ROUTES
    / "opportunities.csv": "87146bbf40851eaef8a7647868131d2e78c59de8db31a01e2be87a5b45fbcf23",
}
BASE = "https://www.sentara.com/en/health-plans/"
PAGES = {
    BASE
    + "plans/individual": "Carrier-wide individual coverage. No named 2027 exchange-plan SBC links verified.",
    BASE
    + "plans/individual/our-plans": "Mixes marketplace and off-exchange information. Exclude off-exchange comparisons.",
    BASE + "plans/individual/open-enrollment-period": "Enrollment dates only.",
    BASE
    + "members/frequently-asked-questions": "Member portal sign-in required for plan documents.",
    "https://www.sentara.com/sitemap-health-plans.xml": "Consumer individual page inventory checked. No plan-specific 2027 SBC route identified.",
    "https://www.sentarahealthplans.com/en/company/policies/terms-of-use-and-disclaimer": "No reproduction or redistribution. No page copies retained.",
    "https://sentara.speridian.com/sentarahealthplans/Individual/AnonymousLogin": "Carrier-linked mixed shopping preview for ZIP 23510, January 1 2027. Displayed 32 options before demographic gate. No plan IDs or prices used.",
}


def records(path):
    with path.open(newline="") as f:
        return [r for r in csv.DictReader(f) if r["issuer"] == "20507"]


def run():
    for p, h in INPUT.items():
        require(digest(p) == h, "Changed prior evidence")
    route = json.loads((ROUTES / "manifest.json").read_bytes())["routes"]
    plans = records(STATE / "plans.csv")
    scope = records(STATE / "offerings.csv")
    held = records(ROUTES / "opportunities.csv")
    keyfields = [
        "hios_id",
        "county",
        "rating_area",
        "network",
        "service_area",
        "partial",
        "zips",
    ]

    def keys(rows):
        return Counter(tuple(r[k] for k in keyfields) for r in rows)

    require(
        len(plans) == 12
        and keys(held) == keys(scope)
        and len(set(keys(held))) == len(held) == 1596,
        "Coverage discrepancy",
    )
    rows = {}
    for p in plans:
        pid = p["hios_id"]
        rr = route[pid]
        links = [r for r in held if r["hios_id"] == pid]
        require(
            pid.startswith("20507VA141")
            and p["network"] == rr["network"] == "VAN001"
            and p["service_area"] == "VAS001"
            and p["exchange"] == "Both"
            and p["effective"] == "2027-01-01"
            and p["expiration"] == "2027-12-31"
            and len({r["county"] for r in links}) == 133
            and all(
                not r["zips"]
                and r["partial"] == "0"
                and int(r["alternate_labels"]) == len(rr["other_index_labels"])
                for r in links
            ),
            "Identity",
        )
        continued = sorted(r["county"] for r in links if r["review"] == "continuing ID")
        require(len(continued) == 97, "Prior screening changed")
        rows[pid] = {
            "preliminary_name": p["name"],
            "additional_index_labels": rr["other_index_labels"],
            "historical_screen": continued,
            "individual_sbc": None,
        }
    require(
        len(rows) == 12
        and sum(bool(v["additional_index_labels"]) for v in rows.values()) == 5,
        "Additional labels",
    )
    return {
        "reviewed": "2026-12-25",
        "observed_public_pages": PAGES,
        "inputs": {str(k): v for k, v in INPUT.items()},
        "plans": rows,
        "limits": "No broker materials. Public page notes are manual observations, not independently verified by offline replay. Additional December disclosure names need reconciliation. Historical screening and preliminary service-area intent do not prove current listings. No new prices, SBC links, or plan-county credit.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
