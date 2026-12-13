"""Keep provider directory evidence tied to a plan year, NPI and practice location."""

import argparse
import csv
import gzip
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ijson
from national_address import street_keys
from national_rx import US, download, filename

MIXED_SOURCES = Path(__file__).with_name("national_mixed.txt").read_text().splitlines()
FLORIDA_BASE = "https://www.bcbsfl.com/DocumentLibrary/Providers/cms/"
FLORIDA_MEDICAL = [FLORIDA_BASE + f"OPD_Providers_{n:02}.json" for n in range(1, 46)]
FLORIDA_RETAIL = [FLORIDA_BASE + f"Prime_Providers_{n:02}.json" for n in range(1, 8)]
AVMED_MEDICAL = [
    f"https://shc-p-001.sitecorecontenthub.cloud/api/public/content/provider{n}.json"
    for n in range(1, 21)
]
AVMED_RETAIL = [
    f"https://shc-p-001.sitecorecontenthub.cloud/api/public/content/esi-provider-network{n}.json"
    for n in ("1a", "2", "3", "4")
]
SHARED_MEDICAL = FLORIDA_MEDICAL + AVMED_MEDICAL
URLS = (
    Path(__file__).with_suffix(".txt").read_text().splitlines()
    + MIXED_SOURCES
    + SHARED_MEDICAL
)


OSCAR = "https://d3ul0st9g52g6o.cloudfront.net/ffm/"
GHC = "https://planfinder.ghcscw.com/cms/"


def check_mixed_rosters(cache):
    from national_sbc import fetch

    for key, base, name in [
        ("oscar", OSCAR, "cms-data-index.json"),
        ("ghc", GHC, "index.json"),
    ]:
        path = fetch(cache / f"{key}-index.json", base + name)
        published = json.loads(path.read_bytes())["provider_urls"]
        reviewed = [u for u in MIXED_SOURCES if u.startswith(base)]
        if not reviewed or sorted(published) != sorted(reviewed):
            raise ValueError(f"Review {key} provider directory changes")


def florida_sources(cache):
    from national_sbc import fetch

    path = fetch(cache / "florida-blue-index.json", FLORIDA_BASE + "index.json")
    published = [
        u.replace("http://", "https://", 1)
        for u in json.loads(path.read_bytes())["provider_urls"]
    ]
    if sorted(published) != sorted(FLORIDA_MEDICAL + FLORIDA_RETAIL):
        raise ValueError("Review Florida Blue medical and pharmacy directory changes")
    path = fetch(
        cache / "avmed-index.json",
        "https://shc-p-001.sitecorecontenthub.cloud/api/public/content/indexfile.json",
    )
    published = json.loads(path.read_bytes())["provider_urls"]
    if sorted(published) != sorted(AVMED_MEDICAL + AVMED_RETAIL):
        raise ValueError("Review AvMed medical and pharmacy directory changes")
    return set(SHARED_MEDICAL)


# First Choice Next puts the practice name before the street on its SC feed.
OFFICE_FIRST = "https://s3.us-west-2.amazonaws.com/prd2-directory-generation-service-machine-readable-json/FCNEXT/providers.json"


def hcsc_sources(cache, *, category="INDIVIDUAL", roster=URLS):
    """Compare the reviewed medical roster with each insurer's live index."""
    from national_sbc import fetch

    required = set()
    states = (
        ("mt", "ok", "tx", "il") if category != "INDIVIDUAL" else ("mt", "ok", "tx")
    )
    for state in states:
        base = f"https://www.bcbs{state}.com/aca-json/{state}/"
        index = fetch(cache / f"index_{state}.json", base + f"index_{state}.json")
        published = {
            url
            for url in json.loads(index.read_bytes())["provider_urls"]
            if f"medical_provider_{category}" in url
        }
        reviewed = {url for url in roster if url.startswith(base)}
        if not published or published != reviewed:
            raise ValueError(
                f"Review {state.upper()} Blue Cross {category} file changes"
            )
        required.update(reviewed)
    return required


def extract(path, plans, current, catalog, *, street_field="address"):
    catalog += ":" + street_field if street_field != "address" else ""
    # Version the intermediate file so an older one-year extraction cannot be reused.
    out = path.with_suffix(".years.csv.gz")
    stamp = out.with_suffix(".catalog")
    if (
        out.exists()
        and out.stat().st_mtime > path.stat().st_mtime
        and stamp.exists()
        and stamp.read_text() == catalog
    ):
        return
    temp = out.with_suffix(".part")
    with (
        gzip.open(path) if path.suffix == ".gz" else path.open("rb") as src,
        gzip.open(temp, "wt", compresslevel=1) as dest,
    ):
        writer = csv.writer(dest)
        for row in ijson.items(src, "item"):
            if not isinstance(row, dict):
                continue
            npi = str(row.get("npi", ""))
            if not npi.isdigit() or len(npi) != 10 or not row.get("name"):
                continue
            matches = set()
            for p in row.get("plans") or []:
                pid = p.get("plan_id")
                years = set(map(str, p.get("years") or []))
                if pid in plans and str(plans[pid]) in years:
                    matches.add(pid)
                if pid in current and "2027" in years:
                    matches.add(pid + "@27")
            if not matches:
                continue
            for address in row.get("addresses") or []:
                state = str(address.get("state")).upper()
                z = str(address.get("zip"))[:5]
                ids = sorted(p for p in matches if p[5:7] == state)
                lines = street_keys(address.get(street_field) or "")
                if ids and z.isdigit() and len(z) == 5 and lines:
                    for line in lines:
                        writer.writerow([npi, z, line, *ids])
    temp.replace(out)
    stamp.write_text(catalog)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    ap.add_argument("--download", action="store_true")
    args = ap.parse_args()
    directory = args.cache / "providers"
    directory.mkdir(parents=True, exist_ok=True)
    if args.download:
        check_mixed_rosters(args.cache)
        required = (
            hcsc_sources(args.cache) | set(MIXED_SOURCES) | florida_sources(args.cache)
        )
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda url: download(directory, url), URLS))
        for url in required:
            source = filename(directory, url)
            if not source.is_file() and not source.with_suffix(".json.gz").is_file():
                raise FileNotFoundError(f"Missing required clinician file {url}")
    plans = {}
    for path in (US / "data").glob("??/*.json"):
        obj = json.loads(path.read_text())
        plans.update({p["id"]: obj["year"] for p in obj["plans"]})
    current = {
        p["id"]: 2027
        for path in (US / "data").glob("??27/*.json")
        for p in json.loads(path.read_bytes())["plans"]
    }
    # A newly added market can match plans in an unchanged provider file.
    catalog = hashlib.sha256(
        json.dumps(["postal-v1", plans, current], sort_keys=True).encode()
    ).hexdigest()
    for url in URLS:
        path = filename(directory, url)
        if not path.exists() and path.with_suffix(".json.gz").exists():
            path = path.with_suffix(".json.gz")
        if path.exists():
            print("Checking", url, flush=True)
            extract(
                path,
                plans,
                current,
                catalog,
                street_field="address_2" if url == OFFICE_FIRST else "address",
            )
        else:
            print("Missing", url, flush=True)
