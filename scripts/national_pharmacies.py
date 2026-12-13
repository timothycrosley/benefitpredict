"""Attach exact HIOS year matches to local NPPES retail pharmacy sites."""

import argparse
import csv
import gzip
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ijson
from national_address import street_keys
from national_clinicians import (
    AVMED_RETAIL,
    FLORIDA_RETAIL,
    MIXED_SOURCES,
    OFFICE_FIRST,
)
from national_rx import SANFORD_PHARMACIES, US, download, filename

SOURCES = (
    Path(__file__).with_suffix(".txt").read_text().splitlines()
    + FLORIDA_RETAIL
    + AVMED_RETAIL
)


# Reuse the mixed medical and retail directories downloaded for clinicians.
MODA = {
    "https://www.modahealth.com/cms-data/providers-AK.json",
    "https://www.modahealth.com/cms-data/providers-OR.json",
}
PRIME = "https://www.bcbsal.org/cms/data/providers_prime.json"
RETAIL_DIRECTORIES = {
    url for url in SOURCES if url in AVMED_RETAIL or "/37160-nd/" in url
}
GENERIC_SITES = (
    MODA
    | set(FLORIDA_RETAIL)
    | {"https://www.bcbsks.com/qhp-data/ProvidersBCBSKS.JSON", PRIME}
)
RETAIL_TYPES = {
    "PHARMACY",
    "RETAIL, INCLUDING CHAINS",
    "RETAIL PHARMACY",
    "COMMUNITY/RETAIL PHARMACY",
    "PHARMACY, COMMUNITY/RETAIL PHARMACY",
    "ITS PHARMACY",
}
MIXED = {
    *MIXED_SOURCES,
    *MODA,
    "https://apps.hf.org/applications/dn/cms_json/files/providers.json",
    "https://assets.harborhealth.com/qhp/mrf/providers.json",
    "https://doc.uhealthplan.utah.edu/individual/json/42261_UT_provider.json",
    "https://senderohealth.com/files/json/providers.json",
    "https://www.healthpartners.com/cms/ffm/PROVIDER.json",
    "https://www22.elevancehealth.com/cms/PROVIDERS_GA_45334.json",
    "https://www22.elevancehealth.com/cms/PROVIDERS_GA_49046.json",
}


def normalized(s):
    return re.sub("[^A-Z0-9]", "", s.upper())


def record_level(levels, key, value):
    label = normalized(str(value))
    if label in {"PREFERRED", "NONPREFERRED"}:
        token = "p" if label == "PREFERRED" else "n"
        if levels.setdefault(key, token) != token:
            levels[key] = "?"


def build(cache):
    lookup = {}
    with (cache / "pharmacies.csv").open() as f:
        for state, z, name, address, city, phone, npi in csv.reader(f):
            lookup[npi] = (state, z, set(street_keys(address)), normalized(phone))
    plans = {}
    for path in (US / "data").glob("??/*.json"):
        data = json.loads(path.read_bytes())
        plans.update({p["id"]: data["year"] for p in data["plans"]})
    current = {
        p["id"]
        for path in (US / "data").glob("??27/*.json")
        for p in json.loads(path.read_bytes())["plans"]
    }
    links = defaultdict(set)
    tiers = defaultdict(dict)
    for url in [*SOURCES, *sorted(MIXED)]:
        street_field = "address_2" if url == OFFICE_FIRST else "address"
        path = filename(cache / ("providers" if url in MIXED else "networks"), url)
        if not path.exists() and path.with_suffix(".json.gz").exists():
            path = path.with_suffix(".json.gz")
        if not path.exists():
            if url in FLORIDA_RETAIL or url in AVMED_RETAIL:
                raise FileNotFoundError(f"Missing Florida pharmacy file {url}")
            print("Missing", url, flush=True)
            continue
        check_kind = (
            url in MIXED
            or url in RETAIL_DIRECTORIES
            or url in GENERIC_SITES
            or url == SANFORD_PHARMACIES
            or "/acadirectory/" in url
        )
        with gzip.open(path) if path.suffix == ".gz" else path.open("rb") as f:
            for item in ijson.items(f, "item"):
                if check_kind:
                    kinds = {s.strip().upper() for s in item.get("facility_type") or []}
                    # Moda, Prime and Blue Cross Kansas use FACILITY for retail stores and other sites. Require a
                    # registered pharmacy NPI and matching street for generic records.
                    retail = kinds.intersection(RETAIL_TYPES)
                    if item.get("type") != "FACILITY" or not (
                        retail or (url in GENERIC_SITES and kinds == {"FACILITY"})
                    ):
                        continue
                npi = str(item.get("npi"))
                if npi not in lookup:
                    continue
                state, z, street, phone = lookup[npi]
                if not any(
                    a.get("state") == state
                    and str(a.get("zip"))[:5] == z
                    and (
                        (
                            street
                            and not street.isdisjoint(
                                street_keys(a.get(street_field) or "")
                            )
                        )
                        or (
                            url not in GENERIC_SITES
                            and len(phone) == 10
                            and normalized(str(a.get("phone"))) == phone
                        )
                    )
                    for a in item.get("addresses", [])
                ):
                    continue
                for plan in item.get("plans", []):
                    pid = plan.get("plan_id")
                    if (
                        pid in current
                        and pid[5:7] == state
                        and "2027" in map(str, plan.get("years") or [])
                    ):
                        links[npi].add(pid + "@27")
                        record_level(tiers[npi], pid + "@27", plan.get("network_tier"))
                    if (
                        pid in plans
                        and pid[5:7] == state
                        and str(plans[pid]) in map(str, plan.get("years") or [])
                    ):
                        links[npi].add(pid)
                        record_level(tiers[npi], pid, plan.get("network_tier"))
        print(url, len(links), flush=True)
    (cache / "pharmacy-tiers.json").write_text(
        json.dumps({npi: t for npi, t in tiers.items() if t})
    )
    (cache / "listed.json").write_text(
        json.dumps({k: sorted(v) for k, v in links.items()})
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    ap.add_argument("--download", action="store_true")
    args = ap.parse_args()
    if args.download:
        (args.cache / "networks").mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda url: download(args.cache / "networks", url), SOURCES))
    build(args.cache)
