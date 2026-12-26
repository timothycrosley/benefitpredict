"""Private cross-check of the preliminary Kentucky Anthem service areas."""

import csv
import json
import tempfile
from collections import defaultdict
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

from scripts.marketplace_kentucky import (
    ANTHEM,
    RATES,
    SOURCE,
    ages,
    digest,
    exhibit,
    pdf,
    unique,
)
from scripts.national_carriers import KY, TRANSITION
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

DISCOVERY = ROOT / "reports/national-coordination/discovery"
AREAS = DISCOVERY / "rbis-areas-v1-d03wgqdy"
PRICES = DISCOVERY / "rbis-rates-v1-zc19vgg3/rates.csv"
COUNTIES = Path("site/us/data/KY.json")
PINS = {
    AREAS
    / "plans.csv": "571da8641c195d69f910c55c9d04ba8c1977c40a31cc4e080aa7dc355a5e5901",
    AREAS
    / "offerings.csv": "90b98fa6225bbe402bb98dbb3a9d3f55a5ce408c5e44e9546b95512a03385962",
    PRICES: "4790a0066fd8c7e21bf6c9f306153334efcf0a50d0b1d22621d094da008ea4df",
    ANTHEM: SOURCE[ANTHEM][1],
    RATES: SOURCE[RATES][1],
}


def prior_areas(counties):
    """Build historical pair sets independently, scoped to the same market."""

    def rows(table, dental):
        with z.open(f"KentuckySBEPUF2026/KY{table}05062026.csv") as f:
            for r in csv.DictReader(TextIOWrapper(f, encoding="cp1252")):
                if (
                    r["BUSINESS YEAR"],
                    r["STATE CODE"],
                    r["ISSUER ID"],
                    r["MARKET COVERAGE"],
                    r[dental],
                ) == ("2026", "KY", "36239", "Individual", "No"):
                    yield r

    areas = defaultdict(set)
    with ZipFile(RATES) as z:
        for r in rows("ServiceAreas", "DENTAL PLAN ONLY"):
            sid = r["SERVICE AREA ID"]
            require(
                not r["ZIP CODE"] and r["PARTIAL COUNTY"] in {"", "false"},
                "Restricted historical area",
            )
            if r["COVER ENTIRE STATE"] == "true":
                require(not r["COUNTY"] and not areas[sid], "Ambiguous statewide area")
                areas[sid] = set(counties)
            else:
                fips = r["COUNTY"].split(" - ")[-1]
                require(
                    r["COVER ENTIRE STATE"] == "false"
                    and fips in counties
                    and fips not in areas[sid],
                    "Bad historical county",
                )
                areas[sid].add(fips)
        plans = unique(
            (
                r
                for r in rows("Plans", "DENTAL ONLY PLAN")
                if r["PLAN ID"] == r["STANDARD COMPONENT ID"] + "-01"
                and r["QHP NONQHP TYPE ID"] in {"Both", "On the Exchange"}
            ),
            lambda r: r["STANDARD COMPONENT ID"],
        )
    return {
        pid: (r["NETWORK ID"], r["SERVICE AREA ID"], areas[r["SERVICE AREA ID"]])
        for pid, r in plans.items()
    }


def candidates(counties, network, rating_areas):
    """Bound possible counties by network and priced geography. No availability inference."""
    require(
        network in {"Pathway HMO", "Pathway Transition HMO"}, "Unexpected DOI network"
    )
    return {
        fips
        for fips, (name, area, *_) in counties.items()
        if area in rating_areas
        and (
            network == "Pathway HMO"
            or name.removesuffix(" County").lower() in TRANSITION
        )
    }


def current(path):
    with path.open(newline="") as f:
        for r in csv.DictReader(f):
            if r["state"] == "KY" and r["hios_id"].startswith("36239KY"):
                yield r


def reconcile():
    for path, sha in PINS.items():
        require(digest(path) == sha, f"Review {path}")
    counties = json.loads(COUNTIES.read_text())
    require(
        len(counties) == 120
        and len(
            candidates(
                counties, "Pathway Transition HMO", {str(a) for a in range(1, 9)}
            )
        )
        == 48,
        "County inventory drift",
    )
    historical = prior_areas(counties)
    text = pdf(ANTHEM)
    on = exhibit(text)
    bands = set(ages(text))
    plans = unique(current(AREAS / "plans.csv"), lambda r: r["hios_id"])
    prices = defaultdict(lambda: defaultdict(set))
    for row in current(PRICES):
        dest = prices[row["hios_id"]][row["area"]]
        require(
            int(row["monthly_cents"]) > 0 and row["age_band"] not in dest,
            "Invalid schedule",
        )
        dest.add(row["age_band"])
    pairs = defaultdict(set)
    for row in current(AREAS / "offerings.csv"):
        pid = row["hios_id"]
        fips = row["county"]
        require(
            all(
                row[k] == plans[pid][k]
                for k in ("network", "service_area", "year", "issuer")
            )
            and row["partial"] == "0"
            and not row["zips"]
            and row["rating_area"] == counties[fips][1]
            and fips not in pairs[pid],
            "Review RBIS geography",
        )
        pairs[pid].add(fips)
    require(
        len(on) == 62 and on.keys() == plans.keys() == pairs.keys() == prices.keys(),
        "Mismatch with DOI exchange IDs",
    )
    result = []
    for pid, (metal, network) in sorted(on.items()):
        p = plans[pid]
        require(
            p["metal"].removeprefix("Expanded ") == metal
            and (
                p["year"],
                p["issuer"],
                p["exchange"],
                p["published"],
                p["effective"],
                p["expiration"],
            )
            == ("2027", "36239", "Both", "Yes", "2027-01-01", "2027-12-31"),
            "Review plan identity",
        )
        require(all(b == bands for b in prices[pid].values()), "Missing prices")
        allowed = candidates(counties, network, prices[pid])
        require(
            allowed == pairs[pid], f"Network and price geography mismatch for {pid}"
        )
        require(
            historical[pid] == (p["network"], p["service_area"], pairs[pid]),
            f"Historical geography changed for {pid}",
        )
        result.append(
            {
                "hios_id": pid,
                "network": p["network"],
                "doi_network": network,
                "service_area": p["service_area"],
                "priced_areas": sorted(prices[pid]),
                "matching_counties": sorted(allowed),
            }
        )
    return result


def main():
    with reservation(100_000_000) as root:
        plans = reconcile()
        out = Path(
            tempfile.mkdtemp(
                prefix="ky-anthem-review-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        report = {
            "private": True,
            "checked_at": datetime.now(UTC).isoformat(),
            "year": 2027,
            "verified_offers_added": 0,
            "reason": "No final 2027 exchange plan-by-county evidence",
            "source_urls": [
                SOURCE[ANTHEM][0],
                SOURCE[RATES][0],
                KY,
                "https://downloads.cms.gov/files/2026-10-20-synthesis.zip",
            ],
            "inputs": {
                str(p): digest(p)
                for p in [*PINS, COUNTIES, Path("scripts/national_carriers.py")]
            },
            "matched_pairs": sum(len(p["matching_counties"]) for p in plans),
            "plans": plans,
        }
        (out / "review.json").write_text(json.dumps(report, indent=2) + "\n")
        print(out, len(plans), report["matched_pairs"])


if __name__ == "__main__":
    main()
