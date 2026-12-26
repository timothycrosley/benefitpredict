"""Offline, hospital-only review of explicitly named Elevate by Medica case rates."""

import csv
import io
import json
import re
import subprocess
from collections import Counter
from zipfile import ZipFile

from scripts.discovery_mmo import SOURCES, records
from scripts.discovery_rates import cents, digest, require
from scripts.discovery_uhc import METHODIST, METHODIST_URL
from scripts.wa_storage import ROOT

BASE = METHODIST.parent
HPT = "https://bestcare.org/sites/default/files/2026-02/470376604-1427147883_Nebraska-Methodist-Hospital_standardcharges.zip"
FACT = "https://partner.medica.com/-/media/documents/provider/fact-sheets/fact-sheet-elevate-by-medica.pdf?hash=EB2671EDE9C5831956F11FC829B0BF03&la=en"
DESIGN = "https://www.medica.com/-/media/Documents/cl/ne-plans/2027/2027-SideBySide-NE-Elevate.pdf"
FILES = {
    "methodist.txt": (
        METHODIST_URL,
        "b0d633caed47cae0c12409f7c3136d8188b5923e7d85da7bcdf2aa795e84d253",
    ),
    "methodist.zip": (
        HPT,
        "9dd14d739afe5a6b11b0501d2bbf2b496a38f5386c814999ab6b6e0afa4470f5",
    ),
    "elevate.pdf": (
        FACT,
        "4a1fd183e585b6b34e2036f04a0fa9828a3e1e3f63c7639b28e95fa95491168f",
    ),
    "side.pdf": (
        DESIGN,
        "6c71f90a93e9cf7fe382f101617419c009109ad4e8f5b76d88a01a42dd5b4740",
    ),
}
LABEL = "Elevate by Medica"
KEY = "Medica|" + LABEL
NOT_USED = (
    "Zero instances of the item or service in the 15 months prior to posting the file."
)


def catalog(inputs):
    def source(kind):
        rel, url, sha = SOURCES[kind]
        path = ROOT / "raw" / rel
        require(digest(path) == sha, "PUF drift")
        inputs[kind] = {"url": url, "sha256": sha, "path": str(path)}
        for row in records(path):
            if (
                row["IssuerId"] == "20305"
                and row["StateCode"] == "NE"
                and row["BusinessYear"] == "2027"
                and row["MarketCoverage"] == "Individual"
                and row["DentalOnlyPlan"] == "No"
            ):
                yield row

    (network,) = [r for r in source("network") if r["NetworkId"] == "NEN004"]
    (area,) = [
        r
        for r in source("area")
        if r["ServiceAreaId"] == "NES004" and r["County"] == "31055"
    ]
    require(
        network["NetworkName"] == LABEL == area["ServiceAreaName"]
        and area["PartialCounty"] == "No"
        and not area["ZipCodes"],
        "Network or area ambiguity",
    )
    plans = {}
    for r in source("attributes"):
        if (
            r["NetworkId"] != network["NetworkId"]
            or r["ServiceAreaId"] != area["ServiceAreaId"]
            or r["QHPNonQHPTypeId"] not in ("On the Exchange", "Both")
            or not r["PlanId"].endswith("-01")
        ):
            continue
        pid = r["StandardComponentId"]
        require(
            r["PlanId"] == pid + "-01"
            and pid not in plans
            and pid[:10] == r["HIOSProductId"] == "20305NE003"
            and r["PlanType"] == "EPO"
            and r["PlanEffectiveDate"] == "2027-01-01"
            and r["PlanExpirationDate"] == "2027-12-31",
            "Plan identity",
        )
        plans[pid] = r["PlanMarketingName"]
    require(len(plans) == 8 and len(set(plans.values())) == 8, "Design count")
    return {"plans": plans, "network": network, "area": area}


def text(path):
    return " ".join(
        subprocess.check_output(["pdftotext", "-layout", path, "-"]).decode().split()
    )


def screen(row, index):
    if (
        row["code|1|type"] != "MS-DRG"
        or row["setting"] != "inpatient"
        or row["billing_class"] != "facility"
    ):
        return "other setting"
    if not re.fullmatch("[0-9]{3}", row["code|1"]) or row["code|1"] == "000":
        return "invalid code"
    if any(
        v.strip()
        for k, v in row.items()
        if k
        in (
            "additional_generic_notes",
            "modifiers",
            "drug_unit_of_measurement",
            "drug_type_of_measurement",
        )
        or re.fullmatch(r"code\|[2-5](?:\|type)?", k)
    ):
        return "additional conditions"
    charge = f"standard_charge|{index}|"
    if (
        row[charge + "methodology"] != "case rate"
        or row[charge + "negotiated_percentage"]
        or row[charge + "negotiated_algorithm"]
    ):
        return "conditional or non-case"
    if (
        not row[charge + "negotiated_dollar"]
        or cents(row[charge + "negotiated_dollar"]) <= 0
    ):
        return "nonpositive"
    count = row["count|" + index]
    notes = row["additional_payer_notes|" + index]
    if count == "0" and notes == NOT_USED:
        return "zero use"
    if notes or not re.fullmatch(r"[1-9]\d*(?: through [1-9]\d*)?", count):
        return "uncertain use or conditions"
    return "case with utilization"


def charges(path):
    result = []
    types = Counter()
    seen = set()
    with ZipFile(path) as z:
        (member,) = z.infolist()
        require(
            member.file_size < 250_000_000
            and member.filename == HPT.split("/")[-1].replace(".zip", ".csv"),
            "Wrong hospital ZIP",
        )
        with io.TextIOWrapper(
            z.open(member), encoding="utf-8-sig", newline=""
        ) as stream:
            reader = csv.reader(stream)
            fields, meta, cols = next(reader), next(reader), next(reader)
            require(
                len(fields) == len(meta)
                and len(cols) == len(set(cols))
                and len(cols) == 210,
                "Table width",
            )
            hospital = dict(zip(fields, meta))
            require(
                meta[7] == "TRUE"
                and hospital["last_updated_on"].strip() == "2026-02-14"
                and hospital["version"] == "3.0.0"
                and hospital["hospital_name"] == "Nebraska Methodist Hospital"
                and hospital["license_number|NE"] == "260008",
                "Attestation",
            )
            locations = [
                {"site": name, "address": address, "npi": npi}
                for name, address, npi in zip(
                    *(
                        hospital[k].split(" | ")
                        for k in ("location_name", "hospital_address", "type_2_npi")
                    ),
                    strict=True,
                )
            ]
            require(
                locations[0]
                == {
                    "site": "Nebraska Methodist Hospital",
                    "address": "8303 Dodge St, Omaha, NE 68114",
                    "npi": "1427147883",
                }
                and len(locations) == 2,
                "Multisite scope",
            )
            for number, data in enumerate(reader, 4):
                require(len(data) == len(cols), "Truncated row")
                if data[2] != "MS-DRG":
                    continue
                row = dict(zip(cols, data))
                code = row["code|1"]
                require(code not in seen, "Repeated MS-DRG")
                seen.add(code)
                issue = screen(row, KEY)
                types[issue] += 1
                if issue in ("case with utilization", "zero use"):
                    result.append(
                        {
                            "source_record": number,
                            "code": "MS-DRG-" + code,
                            "cents": cents(
                                row["standard_charge|" + KEY + "|negotiated_dollar"]
                            ),
                            "count": row["count|" + KEY],
                            "status": issue,
                        }
                    )
    return locations, types, result


def run(out):
    inputs = {}
    for name, (url, sha) in FILES.items():
        require(digest(BASE / name) == sha, "Source drift " + name)
        inputs[name] = {"url": url, "sha256": sha}
    require(
        ("mrf-url: " + HPT) in METHODIST.read_text().splitlines(), "No hospital pointer"
    )
    catalog_rows = catalog(inputs)
    sheet = text(BASE / "elevate.pdf")
    design = text(BASE / "side.pdf").upper()
    sites, counts, result = charges(BASE / "methodist.zip")
    require(
        all(
            s in sheet
            for s in (
                "2026 & 2027 (NE)",
                "Individual and Family",
                "Nebraska Service Area:",
                "Douglas",
                *(s["site"].replace("'", "’") for s in sites),
            )
        ),
        "Check provider sheet",
    )
    require(
        "ON-EXCHANGE PLANS" in design
        and all(
            s.startswith(LABEL + " ") and s[len(LABEL) + 1 :].upper() in design
            for s in catalog_rows["plans"].values()
        ),
        "Check plan names",
    )
    out.mkdir(parents=True, exist_ok=False)
    output = {}
    for status, name in [
        ("case with utilization", "cases.csv"),
        ("zero use", "hold.csv"),
    ]:
        with (out / name).open("x", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(result[0]))
            w.writeheader()
            w.writerows(r for r in result if r["status"] == status)
        output[name] = digest(out / name)
    manifest = {
        "checked": "2026-12-25",
        "hospital_snapshot": "2026-02-14",
        "license": "NE 260008",
        "publisher": "Nebraska Methodist Hospital",
        "sites": sites,
        "scope": "One shared hospital disclosure, no site-specific allocation or double counting. Historical hospital-only product evidence. No estimated patient payment, 2027 contract or physician pricing.",
        "payer": "Medica",
        "plan": LABEL,
        "unit": "MS-DRG facility case",
        "method": "case rate",
        "setting": "inpatient",
        "billing_class": "facility",
        "modifiers": "",
        "other_codes": "",
        "algorithm": "",
        "percentage": "",
        "notes": "",
        "conditions": "No reported conditions in accepted columns. hold.csv records zero instances and is excluded. Do not use generic UHC or Medicare Advantage columns.",
        "inputs": inputs,
        "catalog": catalog_rows,
        "counts": dict(counts),
        "files": output,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )
    print(counts)


if __name__ == "__main__":
    run(BASE / "review")
