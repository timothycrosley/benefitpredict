"""CDPHP rate-sheet controls and segregated issuer-level office schedule evidence."""

import hashlib
import json
import re
import subprocess
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

from scripts.discovery_cdphp import ROOT, SITE, SOURCES, baseline
from scripts.discovery_rates import digest, require
from scripts.discovery_sc_tn import LOCAL, PINS, csv_records

PROOF = "d3b551683a4ab0dd324e522157621f3df82bf99815981722e5e52e909e29e41b"
OVERVIEW = {
    "url": "https://www.cdphp.com/about-us/cdphp-company-overview",
    "sha256": "8a150ca544592d5f2c34cbf4db5587cd8b5b52f68cfc6d1644d40ec27c10c95f",
}
OFFICE = Path("site/us/prices/references/CDPHP.json")


def amount_rows(text):
    amounts = [
        int(Decimal(n.replace(",", "")) * 100)
        for n in re.findall(r"\$([0-9,]+\.\d{2})", text)
    ]
    require(len(amounts) == 66 and min(amounts) > 0, "Sheet dimensions")
    return [amounts[i : i + 11] for i in range(0, len(amounts), 11)]


def rates(proof):
    prior, hashes = baseline()
    require(hashes == proof["prior_hashes"], "Baseline changed")
    areas = proof["areas"]["NYS002"]
    geo = json.loads((SITE / "NY.json").read_bytes())
    data = []
    for name, region in [("f10", "1"), ("f11", "3")]:
        require(
            digest(ROOT / name) == SOURCES[name]["sha256"]
            and SOURCES[name]["url"] in (ROOT / "shopping").read_text(),
            "Changed sheet",
        )
        text = subprocess.check_output(
            ["pdftotext", "-layout", "-q", "-l", "1", str(ROOT / name), "-"], text=True
        )
        require(
            "Pending Department of Financial Services approval" in text
            and "2027 CDPHP Individual" in text
            and "REGION " + region in text,
            "Unexpected rate status",
        )
        county = [c for c in areas if geo[c][1] == region]
        names = (
            re.search(r"includes the following counties:\s+([A-Za-z ,]+)\.", text)
            .group(1)
            .replace(", and ", ", ")
            .split(", ")
        )
        require(sorted(names) == sorted(areas[c] for c in county), "County scope")
        code = re.findall(r"\bIH[A-Z]F\d{4}\b", text)
        require(len(set(code)) == len(code) == 11, "Rate codes")
        table = amount_rows(text.split("Plan Code")[1])
        for i, key in enumerate(code):
            col = [r[i] for r in table]
            pids = {
                pid for (pid, c), p in prior.items() if c in county and key in p["name"]
            }
            (pid,) = pids
            group = proof["plans"][pid]["family"]
            (extended,) = [
                k
                for k, v in proof["plans"].items()
                if "Dep29" in v["name"] and v["family"] == group
            ]
            for c in county:
                basic = prior[pid, c]["rates"][region]
                exp = prior[extended, c]["rates"][region]
                require(
                    [basic[0], basic[1], basic[2], basic[5], exp[2], exp[5]] == col,
                    "Rate discrepancy",
                )
            data.append(
                {
                    "base": pid,
                    "extended": extended,
                    "code": key,
                    "region": region,
                    "sheet": name,
                    "monthly_cents": col,
                }
            )
    return data


def headers():
    for name in ["pricecheck19/sources.csv", "pricecheck19/rates.csv"]:
        require(digest(LOCAL / name) == PINS[LOCAL / name], "Cache changed")
    source = {
        r["sha256"]: r["source_without_query"]
        for r in csv_records("pricecheck19/sources.csv")
        if "cdphp-s3-" in r["source_without_query"]
    }
    require(digest(ROOT / "pricing") == SOURCES["pricing"]["sha256"], "Disclosure page")
    result = {}
    for r in csv_records("pricecheck19/rates.csv"):
        h = r["sha256"]
        if h not in source:
            continue
        u = source[h]
        path = Path(r["path"])
        require(
            u in (ROOT / "pricing").read_text()
            and path.stat().st_size == int(r["stored_bytes"])
            and r["checksum"] == "ok"
            and r["finding"] == "price found",
            "Archive changed",
        )
        with ZipFile(path) as z:
            (f,) = z.namelist()
            with z.open(f) as stream:
                prefix = stream.read(8192)
        header = json.loads(
            prefix.split(b'"provider_references"')[0].rstrip().removesuffix(b",") + b"}"
        )
        label = header["plan_name"]
        require(
            header["reporting_entity_name"] == "CDPHP"
            and header["last_updated_on"] == "2026-11-01"
            and "plan_id" not in header
            and u.endswith("_" + label + "_in-network-rate.zip"),
            "Panel",
        )
        result[label] = {
            "sha256": h,
            "url": u,
            "header": header,
            "prefix_sha256": hashlib.sha256(prefix).hexdigest(),
        }
    require(set(result) == {"CDPHP", "CDPHP-UBI", "CDPHN"}, "Missing schedule")
    return result


def screen(proof, source):
    require(
        digest(OFFICE)
        == "8ef7d4e3c13a379598bb9549a06870a5be9497e2b8e87a4f415c4bbbb5a191ac",
        "Office lookup",
    )
    groups = {}
    for c, row in json.loads(OFFICE.read_bytes()).items():
        if c not in proof["areas"]["NYS002"]:
            continue
        require(
            row["kind"] == "office"
            and all(
                p["url"] == source["url"] and p["updated"] == "2026-11-01"
                for p in row["providers"]
            ),
            "Provenance",
        )
        found = defaultdict(lambda: defaultdict(set))
        for name, entries in row["services"].items():
            code = name.split()[-1]
            require(re.fullmatch(r"[0-9]{5}", code), "Expected office code")
            for idx, kind, basis, low, high in entries:
                require(
                    kind == "professional"
                    and basis == "CDPHP fee schedule"
                    and 0 < low <= high,
                    "Unexpected fee type",
                )
                found[code][row["providers"][idx]["name"]].update([low, high])
        groups[c] = {
            code: sum(len(terms) == 1 for terms in names.values())
            for code, names in found.items()
        }
    return groups


def main():
    file = ROOT / "proof.json"
    require(
        digest(file) == PROOF and digest(ROOT / "overview") == OVERVIEW["sha256"],
        "NY evidence",
    )
    company = (ROOT / "overview").read_text()
    require(
        "HMO, Healthy New York" in company
        and "CDPHP UBI" in company
        and "CDPHN" in company,
        "Legal entity distinction",
    )
    proof = json.loads(file.read_bytes())
    checked = rates(proof)
    sources = headers()
    counts = screen(proof, sources["CDPHP"])
    print(
        json.dumps(
            {
                "proof_sha256": PROOF,
                "overview": OVERVIEW,
                "source_headers": sources,
                "office_hash": digest(OFFICE),
                "held_office_names": counts,
                "rate_columns": [
                    "single",
                    "couple",
                    "subscriber_children",
                    "family",
                    "subscriber_children_dep29",
                    "family_dep29",
                ],
                "pending_control_rates": checked,
                "verified_new_prices": 0,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
