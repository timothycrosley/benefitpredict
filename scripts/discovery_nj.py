"""Link NJ calculator keys to current individual on-exchange URR IDs with independent controls."""

import argparse
import csv
import io
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from .discovery_rates import URL, digest, require
from .national_nj import AH, ROOT, SOURCE, build

URR = "https://www.cms.gov/files/zip/urr-puf-2027.zip"
CARRIERS = {"91762": "AmeriHealth", "91661": "Horizon", "37777": "UnitedHealthcare"}
ADV = "AmeriHealth Advantage"
HOSP = "AmeriHealth Hospital Advantage"


def filings(archive):
    result = {}
    with ZipFile(archive) as z:
        (member,) = [n for n in z.namelist() if "WKSH2" in n]
        with io.TextIOWrapper(z.open(member), encoding="cp1252") as f:
            for r in csv.DictReader(f):
                issuer = r["ISSUER_ID"]
                if issuer not in CARRIERS or (
                    r["MARKET"],
                    r["EXCHANGE"],
                    r["STATE"],
                ) != ("Individual", "Yes", "NJ"):
                    continue
                key = CARRIERS[issuer], r["METAL"], r["PLAN_NAME"]
                pid = r["PLAN_ID"]
                require(
                    r["EFF_DT_PLAN"] == "01/01/2027"
                    and r["PLAN_TYPE"] == "EPO"
                    and r["PROD_ID"] == pid[:10]
                    and pid.startswith(issuer + "NJ")
                    and key not in result
                    and len(pid) == 14,
                    "Ambiguous filing key",
                )
                result[key] = r
    require(
        len(result) == len({p["PLAN_ID"] for p in result.values()}) == 26,
        "Changed exchange roster",
    )
    return result


def tiers(name):
    if ADV in name:
        return ADV
    if HOSP in name:
        return HOSP
    return ""


def geography(brochure, names):
    pages = subprocess.check_output(
        ["pdftotext", "-layout", str(brochure), "-"], text=True
    ).split("\f")
    instructions = " ".join(pages[31].split())
    require(
        "The Local Value network is not available in Hunterdon County." in instructions
        and "AmeriHealth Hospital Advantage is not available in Hunterdon County."
        in instructions,
        "Check Hunterdon exclusions",
    )
    counties = re.search(r"following counties: (Atlantic, .*?Union)\.", instructions)[1]
    advantage = {names[k] for k in counties.replace("and ", "").split(", ")}
    require(
        len(advantage) == 13 and names["Hunterdon"] not in advantage,
        "Review Advantage eligibility",
    )
    return advantage


def run(archive, areas, local, out):
    nj = local / "nj27.pdf"
    brochure = local / "brochure.pdf"
    require(
        digest(archive)
        == "4ede85770aad3f85ceb3c1b038a37dc994f4c80e1ec8a27f2425ca304c79ba94"
        and digest(nj)
        == "9201855d96acbb0e034c7115b8d98994d8db7a1147b6fa201cd13e2b258ddecc"
        and digest(brochure)
        == "a9378e6f8f2e25c63a8e5a05066aaeee88a2b37323a5dc277007ec75084318f2",
        "Check updated NJ inputs",
    )
    inputs = {p.name: digest(p) for p in (archive, nj, brochure, ROOT / "NJ.json")}
    names = {
        v[0].removesuffix(" County"): k
        for k, v in json.loads((ROOT / "NJ.json").read_bytes()).items()
    }
    all_counties = set(names.values())
    advantage = geography(brochure, names)
    held = set()
    footprint = defaultdict(set)
    preliminary = {}
    for file in ("plans.csv", "held.csv", "offerings.csv"):
        path = areas / file
        inputs[file] = digest(path)
        with path.open() as f:
            for row in csv.DictReader(f):
                if row["state"] != "NJ" or row["issuer"] not in CARRIERS:
                    continue
                pid = row["hios_id"]
                if file == "offerings.csv":
                    require(
                        row["partial"] == "0" and not row["zips"],
                        "Review ZIP carve-out",
                    )
                    footprint[pid].add(row["county"])
                else:
                    preliminary[pid] = row
                    if file == "held.csv":
                        held.add(pid)
    stored = defaultdict(dict)
    for c in all_counties:
        path = ROOT / "NJ27" / (c + ".json")
        inputs[path.name] = digest(path)
        for p in json.loads(path.read_bytes())["plans"]:
            if p["id"].startswith("NJ27-"):
                require(c not in stored[p["id"]], "Duplicate site plan")
                stored[p["id"]][c] = p
    records = filings(archive)
    state = build(nj)
    result = {}
    for carrier, metal, name, base, hsa, limited in state["plans"]:
        if carrier not in CARRIERS.values():
            continue
        r = records.pop((carrier, metal, name))
        pid = r["PLAN_ID"]
        key = f"NJ27-{base}"
        tier = tiers(name)
        expected = all_counties
        if limited:
            require(carrier == "AmeriHealth", "Unexpected carrier restriction")
            expected = advantage if tier == ADV else all_counties - {names["Hunterdon"]}
        sites = stored.pop(key)
        require(sites.keys() == expected, "State or issuer geography disagreement")
        prices = [(base * f + 500) // 1000 for f in state["factors"]]
        require(
            len(prices) == 51
            and all(
                p["name"] == name
                and p["issuer"] == carrier
                and p["metal"] == metal
                and p["hsa"] == hsa
                and p["rates"] == {"1": prices}
                for p in sites.values()
            ),
            "Release mismatch",
        )
        alt = preliminary.get(pid, {})
        result[pid] = {
            "county": sorted(expected),
            "state_base_cents": base,
            "name": name,
            "issuer": r["ISSUER_ID"],
            "filing": r["SUB_TRK_NUM"],
            "product": r["PROD_ID"],
            "exchange": r["EXCHANGE"],
            "local_id": key,
            "carrier": carrier,
            "metal": metal,
            "tiered_product": tier,
            "rbis_name": alt.get("name"),
            "rbis_published": alt.get("published"),
            "rbis_network": alt.get("network"),
            "rbis_area": alt.get("service_area"),
            "rbis_extra_excluded": sorted(footprint[pid] - expected),
            "missing_from_published_rbis": sorted(expected - footprint[pid]),
        }
    require(
        not records
        and not stored
        and set(result) >= set(preliminary)
        and held == {"91762NJ0070093", "91762NJ0070007"},
        "Check roster and earlier holds",
    )
    report = {
        "checked": "2026-12-25",
        "sources": [URR, SOURCE, AH, URL],
        "sha256": inputs,
        "plans": result,
        "limits": "Exact name, carrier and metal within individual 2027 on-exchange filings and NJ-approved base schedules. Retain local IDs as aliases. County restrictions from NJ sheet and issuer brochure. Two preliminary unpublished rows and differences remain explicit. No new listings or price counts. Provider network tiers require separate review.",
    }
    with out.open("x") as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write("\n")
    print(len(result), digest(out), sum(len(p["county"]) for p in result.values()))
    print(
        [
            (pid, p["rbis_extra_excluded"])
            for pid, p in result.items()
            if p["rbis_extra_excluded"]
        ]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "areas", "local", "out"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
