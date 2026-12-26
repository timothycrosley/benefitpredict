"""Audit retained SC POS 24 opportunities without promoting broad role fallbacks."""

import csv
import gzip
import json
from collections import Counter
from zipfile import ZipFile

import ijson

from scripts.marketplace_basket import basket
from scripts.marketplace_sc_sites import (
    CONGAREE,
    DIRECTORY,
    FOLDER,
    NPPES,
    ROOT,
    STREET_PIN,
    TAX,
    compatible,
    exact,
    read_review,
    valid,
    wa,
)
from scripts.national_release import hashfile
from scripts.national_verify import require

GROUP = 3800000379
NPI = "1285236083"
CODE = "36415"


def classify(code, prior):
    if code in prior:
        return "prior"
    if compatible("HCPCS", code, TAX):
        return "review clinical role"
    return (
        "role"
        if any(not mod and "24" in pos for _, mod, pos in wa.rules("HCPCS", code))
        else "setting"
    )


def review_counts(a):
    counts = Counter()
    pairs = set()
    held = set()
    for x in a["offerings"]:
        pid = x["plan_id"]
        if not pid.startswith("26065"):
            continue
        p = a["plans"][pid]
        if p["tic_basis"] != "exact":
            continue
        v = a["panels"][p["network"]]
        c = x["county"]
        for code in v["held_service_counts"].get(c, {}).get("facility_24", {}):
            pairs.add((pid, c))
            reason = classify(code, v["prior_basket_codes"].get(c, []))
            counts[reason] += 1
            if reason == "review clinical role":
                held.add((pid, c, code))
    require(
        len(pairs) == 147
        and counts
        == {"prior": 196, "setting": 266, "role": 1715, "review clinical role": 7},
        "SC roles changed",
    )
    require(
        len(held) == 7
        and all(
            c == "45079" and code == CODE and a["plans"][p]["network"] == "SCN005"
            for p, c, code in held
        ),
        "Check residual plan scope",
    )
    require(
        CODE not in wa.ALLCAT
        and (CODE, "Lab tests") in {(x[0], x[2]) for x in basket()},
        "Review fallback",
    )
    return counts, held


def billing():
    path = ROOT / "archive/blobs" / CONGAREE[:2] / (CONGAREE + ".gz")
    require(hashfile(path) == CONGAREE, "SC file changed")
    groups = []
    prices = []
    with gzip.open(path) as f:
        require(b'"last_updated_on":"2026-11-10"' in next(f), "SC date")
        for line in f:
            if b'"provider_group_id":3800000379' in line[:60]:
                obj = json.loads(line.strip().strip(b","))
                require(
                    obj["network_name"] == ["CONGAREE BLUE (HIX)"]
                    and obj["provider_group_id"] == GROUP,
                    "Wrong SC panel",
                )
                groups.extend(obj["provider_groups"])
            elif b'"billing_code":"36415"' in line:
                obj = json.loads(line.strip().strip(b","))
                for rate in obj["negotiated_rates"]:
                    if GROUP in rate.get("provider_references", []):
                        require(
                            obj["negotiation_arrangement"] == "ffs"
                            and obj["billing_code_type"] == "HCPCS"
                            and obj["billing_code"] == CODE,
                            "Wrong SC rate",
                        )
                        prices.extend(rate["negotiated_prices"])
    (price,) = prices
    require(valid(price) and price["negotiated_rate"] == 3, "SC amount changed")
    require(
        len(groups) == 3
        and all(len(g["npi"]) == 1 and g["tin"]["type"] == "ein" for g in groups)
        and len({g["tin"]["value"] for g in groups}) == 1,
        "SC billing scope",
    )
    return {str(g["npi"][0]): g["tin"]["business_name"] for g in groups}


def directory(review, names):
    path = FOLDER / "streets.json"
    require(hashfile(path) == STREET_PIN, "SC address drift")
    sites = json.loads(path.read_bytes())["sites"]
    required = {k for k, v in review["plans"].items() if v["network"] == "SCN005"}
    with ZipFile(NPPES) as z, z.open("othername_pfile_20050523-20261213.csv") as f:
        aliases = set()
        for line in f:
            if line.split(b",", 1)[0].strip(b'"').decode() in names:
                n, name, kind, _ = next(csv.reader([line.decode()]))
                if kind == "3" and name.upper() == names[n]:
                    aliases.add(n)
    require(aliases == set(names), "SC DBA drift")
    details = []
    with DIRECTORY.open("rb") as stream:
        for row in ijson.items(stream, "item"):
            n = row["npi"]
            if n not in names:
                continue
            preferred = {
                p["plan_id"]
                for p in row["plans"]
                if p["network_tier"] == "PREFERRED"
                and p["plan_id_type"] == "HIOS-PLAN-ID"
                and 2027 in p["years"]
            }
            details.append(
                (
                    n,
                    row["last_updated_on"],
                    n in sites and any(exact(a, sites[n]) for a in row["addresses"]),
                    row.get("facility_name") == names[n],
                    row.get("facility_type") == ["AMBULATORY SURGICAL CENTER"],
                    required <= preferred,
                )
            )
    return details


if __name__ == "__main__":
    review = read_review()
    print(review_counts(review))
    print(directory(review, billing()))
