"""Independently check retained 73102 Nebraska ID continuity and directory locations.

No price or network inference. Prior checks refer to plan IDs and directory years,
not 2026 county availability or equivalent plan designs.
"""

import csv
import io
import json
import tempfile
import zipfile
from pathlib import Path

import duckdb
import ijson

from scripts.national_address import street_keys
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/parity20"
SOURCE = ROOT / "reports/national-coordination/discovery/uhc-ne-73102-v1-yz262e84"
DIRECTORY = RAW / "clinicians-8498904ba8690e00"
HOSPITALS = (
    ROOT / "reports/national-discovery/hospital-counties-vsna9bvi/matches.parquet"
)
CATALOG = ROOT / "staging/broad-20261223/release/NE/plans.parquet"
INPUTS = {
    SOURCE
    / "JSON_PLANS_NE.json": "9217c2df41d646e3e26d5fd54fba9260d216871e430ce117b2e054416620c667",
    SOURCE
    / "opportunities.csv": "0a9a7be7d94bf05938c27572dc2ca1ebff9d7d25d3c16179d33ad08fff4cb649",
    RAW
    / "plan-attributes-puf.zip": "25bee7b3122ebf9fb49c3b4eee6fbbf65e9c099785c4e019477ab71b363bdcd9",
    RAW
    / "network-puf.zip": "974acf182f959439f335d747ebcf5c4ca1530c332eab44a932b619b1aeba20fc",
    RAW
    / "service-area-puf.zip": "c192a6df3c6d4993e09061e761c890b08811f357981c53db9fdb6d4d43b5ca6a",
    DIRECTORY: "4d1dc9610f8573480855d994fcc03658f3cf73660b500fe525131cadeae7b3f0",
    HOSPITALS: "4e9f030f1ad93a42d143b8523008485b178611ec07e8ea4d0f9d68629d9ffae9",
    CATALOG: "bbe6af48a598108a1a0ba47ff565c0e871f6a7c881054b47e3ad938749445da9",
}
NEW = "73102NE0090006"
TIER = "NON-PREFERRED"
DATE = "2026-12-15"


def puf(name, state="NE", issuer="73102"):
    with (
        zipfile.ZipFile(RAW / f"{name}-puf.zip") as z,
        z.open(f"{name}-puf.csv") as data,
    ):
        return [
            r
            for r in csv.DictReader(io.TextIOWrapper(data, encoding="utf-8-sig"))
            if (
                r["BusinessYear"],
                r["StateCode"],
                r["IssuerId"],
                r["MarketCoverage"],
                r["DentalOnlyPlan"],
            )
            == ("2027", state, issuer, "Individual", "No")
        ]


def continuity(marketed, attributes, count=15, new=frozenset({NEW})):
    years = {2026: {}, 2027: {}}
    for row in marketed:
        (year,) = row["years"]
        pid = row["plan_id"]
        require(
            row["plan_id_type"] == "HIOS-PLAN-ID"
            and row["network"] == [{"network_tier": TIER}]
            and pid not in years[year],
            "Issuer ID or tier drift",
        )
        years[year][pid] = row["marketing_name"]
    plans = {}
    for r in attributes:
        pid = r["StandardComponentId"]
        prior = pid in years[2026]
        require(
            r["PlanId"].startswith(pid + "-")
            and r["HIOSProductId"] == pid[:10]
            and r["QHPNonQHPTypeId"] == "Both"
            and r["IsNewPlan"] == ("Existing" if prior else "New"),
            "Variant or prior status mismatch",
        )
        data = {
            "prior": prior,
            "product": pid[:10],
            "network": r["NetworkId"],
            "area": r["ServiceAreaId"],
            "cms_name": r["PlanMarketingName"],
            "issuer_name": years[2027][pid],
        }
        require(plans.setdefault(pid, data) == data, "Conflicting variants")
    require(
        len(plans) == count
        and set(plans) == set(years[2027])
        and set(years[2026]) == set(plans) - new
        and new <= plans.keys(),
        "Unexpected issuer year set",
    )
    return plans


def matched(record, site, state="NE"):
    if (
        record["type"] != "FACILITY"
        or record["npi"] != site["npi"]
        or record["last_updated_on"] != DATE
        or "ACUTE CARE HOSPITAL" not in record["facility_type"]
    ):
        return False
    return any(
        a["state"] == state
        and a["zip"] == site["postal"]
        and a["city"].upper() == site["city"]
        and set(street_keys(a["address"])) & set(street_keys(site["street"]))
        for a in record["addresses"]
    )


def check_directory(record, plans):
    require(
        len(record["plans"]) == len(plans)
        and {p["plan_id"] for p in record["plans"]} == set(plans),
        "Directory ID mismatch",
    )
    for p in record["plans"]:
        require(
            p["plan_id_type"] == "HIOS-PLAN-ID"
            and p["network_tier"] == TIER
            and p["years"]
            == ([2026, 2027] if plans[p["plan_id"]]["prior"] else [2027]),
            "Directory evidence drift",
        )


def audit():
    for path, digest in INPUTS.items():
        require(hashfile(path) == digest, f"Unexpected source {path}")
    (network,) = puf("network")
    (area,) = puf("service-area")
    require(
        network["NetworkId"] == "NEN011"
        and area["ServiceAreaId"] == "NES011"
        and area["CoverEntireState"] == "Yes"
        and not any(area[k] for k in ["County", "PartialCounty", "ZipCodes"]),
        "Scope drift",
    )
    plans = continuity(
        json.loads((SOURCE / "JSON_PLANS_NE.json").read_text()), puf("plan-attributes")
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "450MB", "max_temp_directory_size": "0GB"}
    ) as db:
        catalog = db.execute(
            "select plan_id,network_name,list(county order by county) from read_parquet(?) where year=2027 and starts_with(plan_id,'73102') group by all",
            [str(CATALOG)],
        ).fetchall()
        require(
            len(catalog) == len(plans) and {p for p, _, _ in catalog} == set(plans),
            "Catalog mismatch",
        )
        for pid, name, counties in catalog:
            plan = plans[pid]
            require(
                counties == [f"31{i:03}" for i in range(1, 186, 2)]
                and name == network["NetworkName"]
                and plan["network"] == network["NetworkId"]
                and plan["area"] == area["ServiceAreaId"],
                "County/network mismatch",
            )
            plan["counties"] = counties
        rows = db.execute(
            "select npi,ccn,county,postal,city,street from read_parquet(?) where state='NE' and county=previous and npi in ('1427147883','1609007525')",
            [str(HOSPITALS)],
        )
        keys = [c[0] for c in rows.description]
        hospitals = {r[0]: dict(zip(keys, r, strict=True)) for r in rows.fetchall()}
        require(len(hospitals) == 2, "Missing crosswalk")
    sites = []
    with DIRECTORY.open("rb") as data:
        for index, r in enumerate(ijson.items(data, "item")):
            site = hospitals.get(r["npi"])
            if site and matched(r, site):
                check_directory(r, plans)
                for pid, plan in plans.items():
                    require(site["county"] in plan["counties"], "Out of scope")
                    sites.append(
                        dict(
                            **site,
                            plan_id=pid,
                            tier=TIER,
                            observed=DATE,
                            directory_index=index,
                            facility=r["facility_name"],
                        )
                    )
    fields = ("plan_id", "county", "npi", "ccn", "tier", "observed")
    with (SOURCE / "opportunities.csv").open() as data:
        expected = {tuple(row[k] for k in fields) for row in csv.DictReader(data)}
    require(
        len(sites) == len(expected) == 30
        and {tuple(row[k] for k in fields) for row in sites} == expected,
        "Unconfirmed facility or duplicate",
    )
    return {
        "plans": plans,
        "sites": sites,
        "inputs": {str(k): v for k, v in INPUTS.items()},
        "network_name": network["NetworkName"],
        "scope": "Exact issuer IDs and directory years only. No binding of prices or 2026 county scope.",
    }


if __name__ == "__main__":
    report = audit()
    with reservation(5000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="ne-73102-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        out = folder / "report.json"
        out.write_text(json.dumps(report, indent=2, sort_keys=True))
        print(out, hashfile(out))
