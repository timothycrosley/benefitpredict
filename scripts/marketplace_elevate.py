"""Independent historical-only audit for Elevate by Medica in Nebraska.

The hospital's product terms apply to its disclosure as a whole. Neither a
current contract nor a site-specific allocation is established. No DB writes.
"""

import csv
import io
import json
import re
import subprocess
import tempfile
import zipfile
from collections import Counter
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts import marketplace_ne_plans as ne
from scripts.marketplace_basket import basket
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SOURCE = ROOT / "reports/national-coordination/discovery/ne-elevate-v1-dw7_abg9"
LABEL = "Elevate by Medica"
KEY = "Medica|" + LABEL
FREMONT = ROOT / "raw/national-coverage/elevate/fremont.zip"
MEDICA_DIGEST = "2db2788020d0d6b2f49763dec8b17158fb8a8663d18fea68e38c7044c6dccb52"
MEDICA = (
    Path(__file__).resolve().parents[3]
    / "national-discovery/benefitpredict/build/discovery-medica/latest.json"
)
OLD = ne.SOURCE / "methodist.zip"
INDEX = ne.SOURCE / "methodist.txt"
INPUTS = {
    FREMONT: "91e13fa171b92a9ab419b8ffa9e347a3fba90be6536b3deb9008dfb5fff0048f",
    FREMONT.with_suffix(
        ".json"
    ): "2728ce38f74e2e2f73da21ac7c036249f7a09d821df951d8f97522fa7577c16b",
    **{
        p: d
        for p, d in ne.INPUTS.items()
        if p == ne.CATALOG or p.name.endswith("-puf.zip")
    },
    SOURCE
    / "manifest.json": "034c871d3f302a140feef37ab8fe55f6544a83ddd369017d5d697a2f34b81a31",
}


def pdf(path):
    return " ".join(
        subprocess.check_output(["pdftotext", "-layout", str(path), "-"])
        .decode()
        .split()
    )


def catalog(manifest):
    (network,) = [
        r for r in ne.puf("network", "NE", "20305") if r["NetworkId"] == "NEN004"
    ]
    areas = [
        r
        for r in ne.puf("service-area", "NE", "20305")
        if r["ServiceAreaId"] == "NES004"
    ]
    counties = sorted(r["County"] for r in areas)
    require(
        network == manifest["catalog"]["network"]
        and network["NetworkName"] == LABEL
        and len(set(counties)) == len(areas) == 34
        and all(
            r["ServiceAreaName"] == LABEL
            and r["PartialCounty"] == "No"
            and not r["ZipCodes"]
            for r in areas
        ),
        "Network or service area",
    )
    plans = {}
    for r in ne.puf("plan-attributes", "NE", "20305"):
        if r["HIOSProductId"] != "20305NE003":
            continue
        pid = r["StandardComponentId"]
        require(
            r["NetworkId"] == "NEN004"
            and r["ServiceAreaId"] == "NES004"
            and r["PlanType"] == "EPO"
            and r["QHPNonQHPTypeId"] == "Both"
            and r["PlanEffectiveDate"] == "2027-01-01"
            and r["PlanExpirationDate"] == "2027-12-31"
            and r["PlanId"].startswith(pid + "-"),
            "PUF scope",
        )
        data = {"name": r["PlanMarketingName"], "status": r["IsNewPlan"]}
        require(plans.setdefault(pid, data) == data, "Variant disagreement")
    require(
        len(plans) == 8
        and {k: v["name"] for k, v in plans.items()} == manifest["catalog"]["plans"],
        "Plan mismatch",
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "300MB", "max_temp_directory_size": "0GB"}
    ) as db:
        rows = db.execute(
            "select plan_id,county,county_name from read_parquet(?) where year=2027 and starts_with(plan_id,'20305NE003') and network_name=?",
            [str(ne.CATALOG), LABEL],
        ).fetchall()
    require(
        len(rows) == 272
        and {(p, c) for p, c, _ in rows} == {(p, c) for p in plans for c in counties},
        "Catalog county scope",
    )
    names = {c: name.removesuffix(" County") for _, c, name in rows}
    ordered = sorted(names.values())
    comparison = pdf(SOURCE / "side.pdf")
    fact = pdf(SOURCE / "elevate.pdf")
    require(
        ", ".join(ordered[:-1]) + " & York" in comparison
        and ", ".join(ordered[:-1]) + ", and York" in fact,
        "Issuer county roster",
    )
    require(
        "ON-EXCHANGE PLANS" in comparison
        and "2027" in comparison
        and all(
            p["name"].removeprefix(LABEL + " ").upper()
            in comparison.split("ON-EXCHANGE PLANS", 1)[1][:260]
            for p in plans.values()
        ),
        "Plan names",
    )
    require(
        all(
            name in fact
            for name in (
                "Nebraska Methodist Hospital",
                "Methodist Women’s Hospital",
                "Methodist Fremont Health",
                "2026 & 2027 (NE)",
            )
        ),
        "Issuer facility roster",
    )
    return plans, names


def screen(r, key=KEY):
    charge = "standard_charge|" + key + "|"
    if not (
        r["billing_class"] == "facility"
        and r["setting"] == "inpatient"
        and r["code|1|type"] == "MS-DRG"
        and re.fullmatch("[0-9]{3}", r["code|1"])
        and r["code|1"] != "000"
    ):
        return "invalid scope"
    if any(
        v.strip()
        for k, v in r.items()
        if k
        in (
            "modifiers",
            "drug_unit_of_measurement",
            "drug_type_of_measurement",
            "additional_generic_notes",
        )
        or re.fullmatch(r"code\|[2-9](\|type)?", k)
    ):
        return "additional conditions"
    if (
        r[charge + "methodology"] != "case rate"
        or r[charge + "negotiated_percentage"]
        or r[charge + "negotiated_algorithm"]
    ):
        return "conditional or non-case"
    value = r[charge + "negotiated_dollar"]
    if not re.fullmatch(r"[0-9]+(\.[0-9]{1,2})?", value) or Decimal(value) <= 0:
        return "nonpositive or invalid"
    count = r["count|" + key]
    if count == "0":
        return "zero use"
    if r["additional_payer_notes|" + key] or not re.fullmatch(
        "[1-9][0-9]*(?: through [1-9][0-9]*)?", count
    ):
        return "notes or uncertain use"
    return "case with utilization"


def charges(path, url, units, key=KEY):
    charge = "standard_charge|" + key + "|"
    require("mrf-url: " + url in INDEX.read_text().splitlines(), "Publisher pointer")
    counts = Counter()
    cases = []
    seen = set()
    with zipfile.ZipFile(path) as z:
        (member,) = z.infolist()
        require(
            member.filename == url.split("/")[-1].replace(".zip", ".csv")
            and member.file_size < 250000000,
            "Unexpected member",
        )
        with io.TextIOWrapper(z.open(member), encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            labels, values, cols = next(reader), next(reader), next(reader)
            meta = dict(zip(labels, values, strict=True))
            require(
                len(cols) == len(set(cols))
                and values[7] == "TRUE"
                and meta["version"] == "3.0.0",
                "Header",
            )
            require(
                charge + "negotiated_dollar" in cols, "Missing exact product column"
            )
            for record, row in enumerate(reader, 4):
                require(len(cols) == len(row), "Width mismatch")
                if row[2] != "MS-DRG":
                    continue
                data = dict(zip(cols, row, strict=True))
                code = "MS-DRG-" + data["code|1"]
                require(code not in seen, "Duplicate DRG")
                seen.add(code)
                if path == FREMONT:
                    require(
                        data[charge + "methodology"] == "other"
                        and data[charge + "negotiated_algorithm"],
                        "Revisit Fremont",
                    )
                    data["code|1"] = data["code|1"].zfill(3)
                status = screen(data, key)
                counts[status] += 1
                if status == "case with utilization":
                    cases.append(
                        {
                            "source_record": record,
                            "code": code,
                            "cents": int(
                                100 * Decimal(data[charge + "negotiated_dollar"])
                            ),
                            "count": data["count|" + key],
                            "status": status,
                        }
                    )
    return {
        "publisher": meta["hospital_name"],
        "locations": meta["location_name"],
        "addresses": meta["hospital_address"],
        "npis": meta["type_2_npi"],
        "license": meta["license_number|NE"],
        "date": meta["last_updated_on"].strip(),
        "url": url,
        "counts": dict(counts),
        "cases": cases,
        "basket": [r for r in cases if r["code"] in units],
    }


def audit(metadata=MEDICA):
    manifest = json.loads((SOURCE / "manifest.json").read_text())
    inputs = INPUTS.copy()
    for path in [OLD, INDEX, SOURCE / "side.pdf", SOURCE / "elevate.pdf"]:
        inputs[path] = manifest["inputs"][path.name]["sha256"]
    casefile = SOURCE / "cases.csv"
    inputs[casefile] = manifest["files"]["cases.csv"]
    for path, digest in inputs.items():
        require(hashfile(path) == digest, f"Unexpected source {path}")
    plans, names = catalog(manifest)
    units = {r[0] for r in basket()}
    hospital = charges(OLD, manifest["inputs"]["methodist.zip"]["url"], units)
    require(
        hospital["counts"] == manifest["counts"]
        and hospital["date"] == "2026-02-14"
        and hospital["publisher"] == "Nebraska Methodist Hospital"
        and hospital["license"] == "260008"
        and hospital["npis"] == "1427147883 | 1336470558",
        "Hospital scope",
    )
    with casefile.open() as f:
        expected = list(csv.DictReader(f))
    require(
        [{k: str(v) for k, v in r.items()} for r in hospital["cases"]] == expected,
        "Case mismatch",
    )
    receipt = json.loads(FREMONT.with_suffix(".json").read_bytes())
    require(
        receipt["http"] == 200 and receipt["sha256"] == inputs[FREMONT],
        "Fremont receipt",
    )
    fremont = charges(FREMONT, receipt["url"], units, LABEL + "|" + LABEL)
    require(
        fremont["npis"] == "1033698543"
        and fremont["date"] == "2026-02-16"
        and fremont["publisher"] == "Methodist Fremont Health"
        and fremont["counts"] == {"conditional or non-case": 766},
        "Fremont evidence",
    )
    disclosures = [hospital, fremont]
    require(hashfile(metadata) == MEDICA_DIGEST, "Medica metadata changed")
    files = json.loads(metadata.read_bytes())["files"]
    require(
        len(files) == 254 and {r["lastUpdatedOn"] for r in files} == {"2026-03-01"},
        "Revisit Medica refresh",
    )
    routes = [
        r["filePath"]
        for r in files
        if r["fileSchema"] == "IN_NETWORK_RATES"
        and any(
            p["planId"] == "20305NE003"
            and p["planIdType"] == "hios"
            and p["planMarketType"] == "individual"
            for p in r["reportingPlans"]
        )
    ]
    require(
        len(routes) == 3
        and any("2025-11-20_Elevate_by_Medica-NE" in r for r in routes),
        "Revisit Medica routes",
    )
    attempts = [
        {
            "url": "https://www.medica.com/transparency-in-coverage",
            "status": 403,
            "failure": "access restriction",
        },
        {
            "url": "https://medica.healthsparq.com/healthsparq/public/",
            "failure": "insufficient matching evidence",
        },
        {
            "source": "latest.json",
            "sha256": MEDICA_DIGEST,
            "updated": "2026-03-01",
            "routes": routes,
            "failure": "stale source",
        },
    ]
    return {
        "checked": "2026-12-25",
        "attempts": attempts,
        "inputs": {str(k): v for k, v in inputs.items()},
        "plans": plans,
        "counties": names,
        "disclosures": disclosures,
        "scope": "Historical hospital product terms only. Shared files count once. No site allocations, current contract, plan-level price, or enrollee payment inferred.",
    }


if __name__ == "__main__":
    report = audit()
    with reservation(5000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="ne-elevate-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        (folder / "latest.json").write_bytes(MEDICA.read_bytes())
        require(hashfile(folder / "latest.json") == MEDICA_DIGEST, "Medica copy")
        out = folder / "report.json"
        out.write_text(json.dumps(report, indent=2, sort_keys=True))
        print(out, hashfile(out))
