"""Audit 2027 Maine Anthem exchange identities without adopting Off MP Twin SBCs."""

import csv
import json
import tempfile
from datetime import UTC, datetime
from io import TextIOWrapper
from zipfile import ZipFile

import duckdb

from scripts.marketplace_kentucky import digest, unique, urr
from scripts.marketplace_kentucky_anthem import AREAS, PINS, PRICES
from scripts.marketplace_maine import COUNTIES, INPUTS, PRIOR, STANDARD, prior_counties
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

VARIANTS = ROOT / "staging/national-coverage/rbis-benefits-x4mn7_zp/variants.parquet"


def twin(parent, exchange):
    return (
        parent.endswith(", Off MP Twin")
        and " X" in exchange
        and exchange.replace(" X", "", 1) == parent.removesuffix(", Off MP Twin")
    )


def read(path):
    with path.open() as f:
        for r in csv.DictReader(f):
            if r["state"] == "ME" and r["hios_id"].startswith("48396ME"):
                yield r


def audit():
    for p, h in {
        PRIOR: INPUTS[PRIOR],
        VARIANTS: "007612c9af3c823c3f04204673f8a60f10cf2dfcd32b7f9b0e453ab097744d4d",
        **{p: PINS[p] for p in (PRICES, AREAS / "plans.csv", AREAS / "offerings.csv")},
    }.items():
        require(digest(p) == h, f"Input changed: {p}")
    counties = json.loads(COUNTIES.read_bytes())
    plans = {k: r for k, r in urr("ME", 2027).items() if r["issuer"] == "48396"}
    historical = prior_counties(counties, plans)
    with ZipFile(PRIOR) as z, z.open("MEPlans05052026.csv") as f:
        previous = unique(
            (
                r
                for r in csv.DictReader(TextIOWrapper(f, encoding="cp1252"))
                if r["PLAN ID"].endswith("-01")
                and r["STANDARD COMPONENT ID"] in plans
                and r["PLAN ID"] == r["STANDARD COMPONENT ID"] + "-01"
            ),
            lambda r: r["STANDARD COMPONENT ID"],
        )
    parent = unique(read(AREAS / "plans.csv"), lambda r: r["hios_id"])
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db:
        q = db.execute(
            """select plan_id,variant_name,network_id,source_line from read_parquet(?)
        where state='ME' and starts_with(plan_id,'48396ME') and variant='Exchange variant (no CSR)'
        and published='Yes' and effective='2027-01-01' and expires='2027-12-31'""",
            [str(VARIANTS)],
        )
        variants = unique(q.fetchall(), lambda r: r[0])
    require(
        len(plans) == 24
        and plans.keys()
        == historical.keys()
        == previous.keys()
        == parent.keys()
        == variants.keys(),
        "Anthem plan universe",
    )
    areas = {pid: set() for pid in plans}
    for r in read(PRICES):
        require(int(r["monthly_cents"]) > 0, "Bad price")
        areas[r["hios_id"]].add(r["area"])
    offers = unique(
        read(AREAS / "offerings.csv"), lambda r: (r["hios_id"], r["county"])
    )
    require(
        offers.keys() == {(pid, c) for pid, codes in historical.items() for c in codes},
        "Historical county mismatch",
    )
    out = []
    for pid, p in plans.items():
        old = previous[pid]
        new = parent[pid]
        _, exchange, network, line = variants[pid]
        require(
            old["QHP NONQHP TYPE ID"] == "Both"
            and twin(old["PLAN MARKETING NAME"], old["PLAN VARIANT MARKETING NAME"]),
            "Historical twin conflict",
        )
        require(
            exchange == p["name"]
            and new["exchange"] == "Both"
            and twin(new["name"], exchange),
            "Current twin conflict",
        )
        require(
            network == new["network"] == old["NETWORK ID"]
            and new["service_area"] == old["SERVICE AREA ID"],
            "Service area drift",
        )
        require(
            set(historical[pid])
            == {fips for fips, (_, a, *_) in counties.items() if a in areas[pid]},
            "Price area mismatch",
        )
        for c in historical[pid]:
            row = offers[pid, c]
            require(
                row["network"] == network
                and row["service_area"] == new["service_area"]
                and row["partial"] == "0"
                and not row["zips"]
                and row["rating_area"] == counties[c][1],
                "Restricted county",
            )
        out.append(
            {
                "hios_id": pid,
                "exchange_name": exchange,
                "filing": p["submission"],
                "variant_line": line,
                "parent": new["name"],
                "service_area": new["service_area"],
                "network": network,
                "matching_counties": historical[pid],
            }
        )
    return out


def bronze_samples(plans):
    """Check pre-withdrawal carrier-labeled observations without promoting them."""
    require(digest(STANDARD) == INPUTS[STANDARD], "Review November observations")
    sample = json.loads(STANDARD.read_bytes())
    counties = json.loads(COUNTIES.read_bytes())
    filings = urr("ME", 2027)
    prices = unique(
        (r for r in read(PRICES) if r["age_band"] == "40"),
        lambda r: (r["hios_id"], r["area"]),
    )
    checks = []
    for fips, obs in sample["counties"].items():
        area = counties[fips][1]
        candidates = [
            p["hios_id"]
            for p in plans
            if fips in p["matching_counties"]
            and filings[p["hios_id"]]["metal"] == "Bronze"
        ]
        require(len(candidates) == 3, "Review Bronze inventory")
        low, pid = min(
            (int(prices[pid, area]["monthly_cents"]), pid) for pid in candidates
        )
        observed = obs["prices"][0]
        checks.append(
            {
                "county": fips,
                "sample_carrier": obs["carrier"],
                "sample_cents": observed,
                "lowest_preliminary_anthem_id": pid,
                "lowest_preliminary_anthem_cents": low,
                "anthem_difference_cents": low - observed
                if obs["carrier"] == "Anthem"
                else None,
            }
        )
    return {
        "source": sample["source"],
        "sample_date": "2026-11-08",
        "sample_type": "age 40 single non-smoker, one ZIP per county",
        "rows": checks,
    }


def main():
    plans = audit()
    samples = bronze_samples(plans)
    with reservation(10_000_000) as root:
        out = data_directory(root / "staging/national-coverage")
        path = tempfile.mkdtemp(prefix="me-anthem-review-", dir=out)
        report = {
            "private": True,
            "year": 2027,
            "reviewed_at": datetime.now(UTC).isoformat(),
            "verified_offers_added": 0,
            "reason": "Preliminary counties. Off MP Twin SBCs excluded.",
            "plans": plans,
            "pre_withdrawal_check": samples,
        }
        (out / path / "review.json").write_text(json.dumps(report, indent=2) + "\n")
        print(path, len(plans), sum(len(p["matching_counties"]) for p in plans))


if __name__ == "__main__":
    main()
