"""Exact secondary-site corroboration from the retained CMS Doctors and Clinicians file."""

import csv
import json
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_ky_expand import SHARED
from scripts.marketplace_ambetter_ky_secondary import (
    CONFIG,
    DIR,
    RAW,
    STATES,
    ZIP_SHA,
    norm,
    review,
    save,
)
from scripts.marketplace_extensions import validate_files
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

BASE = ROOT / "staging/national-coverage/participation-k25jl8pj"
DIGEST = "38fb3898123ef517e616cf641e8a167244f50cc712dacd2498612653ac238db6"
DAC = RAW / "mj5m-pzi6.csv"
HASH = "5069ba74f0926e08f838a363a8503db9e9c3ad6466d70484ea01285364914015"
MARKETS = {
    **STATES,
    "AL": "01",
    "MI": "26",
    "TN": "47",
    "IN": "18",
    "OK": "40",
    "KS": "20",
    "IL": "17",
}


def addresses():
    require(
        hashfile(BASE / "manifest.json") == DIGEST
        and hashfile(DIR / "evidence.json") == SHARED,
        "Changed panel",
    )
    validate_files(DIR, json.loads((DIR / "evidence.json").read_bytes())["files"])
    require(
        hashfile(DAC) == HASH and hashfile(RAW / "zipcounty") == ZIP_SHA,
        "CMS address input drift",
    )
    county = defaultdict(set)
    with (RAW / "zipcounty").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="|"):
            county[r["GEOID_ZCTA5_20"]].add(r["GEOID_COUNTY_20"])
    with duckdb.connect(config=CONFIG) as d:
        sites = {
            (n, st, c, z, norm(street), norm(suite))
            for n, st, c, z, street, suite in d.execute(
                "select distinct npi,state,city,postal,street,suite from read_parquet(?) where state in (from unnest(?))",
                [str(DIR / "addresses.parquet"), list(MARKETS)],
            ).fetchall()
        }
    result = defaultdict(set)
    with DAC.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        require(
            header[0] == "NPI"
            and header[21:27]
            == ["adr_ln_1", "adr_ln_2", "ln_2_sprs", "City/Town", "State", "ZIP Code"],
            "CMS address schema",
        )
        for r in reader:
            state = r[25]
            if state not in MARKETS or r[23].upper() == "Y":
                continue
            key = (r[0], state, norm(r[24]), r[26][:5], norm(r[21]), norm(r[22]))
            if key in sites and len(county[key[3]]) == 1:
                fips = next(iter(county[key[3]]))
                if fips.startswith(MARKETS[state]):
                    result[state].add((*key, fips))
    return result


def run():
    sites = addresses()
    meta = json.loads((BASE / "manifest.json").read_bytes())
    registry = hashfile(REG / "registry.parquet")
    for state in MARKETS:
        key = state + "-sites" if state in STATES else state
        ref = meta["regional_reviews"][key]
        folder = Path(ref["folder"])
        require(hashfile(folder / "evidence.json") == ref["sha256"], "Primary changed")
        with duckdb.connect(config=CONFIG) as d:
            details = review(d, state, sites[state], folder, registry)
            if d.execute("select 1 from fresh limit 1").fetchall():
                details.update(cms_dac=HASH, prior_panel=key)
                save(d, state, folder, details, "-dac")


if __name__ == "__main__":
    run()
