"""Georgia exchange comparison of two published runs with one stated date."""

import io
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts import discovery_ga_facilities as ga
from scripts.discovery_dac_subset import Hashed
from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT

BASE = ROOT / "raw/national-discovery/ga60224-dec"
OUT = Path("build/discovery-ga-facilities")
OLD = ga.FILES[ga.CARE]
NEW = "a060588c51b30aaefd6b589586fd184a89eae169869d8848a4391a85d217ee3b"
ZIP = BASE / "specific.zip"
REG = ROOT / "staging/national-providers-20261220/registry.parquet"
PRIOR = ROOT / "normalized/national-20261220" / OLD / "providers.parquet"
NETWORK = "Georgia Health Insurance Exchange - Medical"


def project():
    require(
        digest(ZIP) == NEW
        and digest(PRIOR)
        == "d954241e82fa8f1b8ec6837b98e6f98c691618a10e191f1a449a018504289d9a",
        "Rate files changed",
    )
    new = set()
    with ZipFile(ZIP) as z:
        for k in z.infolist():
            require(k.file_size < 10000000, "Part limit")
            if k.filename.endswith("index.json"):
                continue
            with z.open(k) as f:
                for r in ijson.items(f, "provider_references.item"):
                    require(r["network_name"] == NETWORK, "Network change")
                    for g in r["provider_groups"]:
                        new.update(map(str, g["npi"]))
    agency = OUT / "hh.json"
    require(digest(agency) == ga.HH_SHA, "Agency list changed")
    agencies = json.loads(agency.read_bytes())["results"]
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "165MB", "temp_directory": ""}
    ) as db:
        old = {
            r[0]
            for r in db.execute(
                "select distinct npi from read_parquet(?)", [str(PRIOR)]
            ).fetchall()
        }
        selected = {
            row[0]: row[1:]
            for row in db.execute(
                """select npi,city,postal,county,tax,organization
           from read_parquet(?) where state='GA' and kind='2' and npi in (select unnest(?))""",
                [str(REG), sorted(old | new)],
            ).fetchall()
        }
        plans = {
            p
            for (p,) in db.execute(
                """select distinct plan_id from read_parquet(?) where year=2027 and network=?""",
                [
                    str(ROOT / "staging/broad-20261223/release/GA/plans.parquet"),
                    ga.NETWORK[ga.CARE],
                ],
            ).fetchall()
        }
    require(len(set(selected) & old) == 187 and len(plans) == 19, "Scope changed")
    name, pin = ga.DIR[ga.CARE]
    matches = defaultdict(list)
    stats = Counter()
    with (ROOT / "raw/parity20" / name).open("rb") as source:
        raw = Hashed(source)
        with io.BufferedReader(raw, buffer_size=512000) as f:
            for idx, r in enumerate(ijson.items(f, "item")):
                n = r["npi"]
                if n not in selected:
                    continue
                ps = ga.eligible(r, plans)
                if not ps:
                    continue
                require(
                    r["last_updated_on"] == ga.DIRECTORY_DATES[ga.CARE],
                    "Directory changed",
                )
                city, postal, county, tax, org = selected[n]
                stats[r["type"]] += 1
                for j, a in enumerate(r["addresses"]):
                    if (
                        a["state"] != "GA"
                        or ga.token(city) != ga.token(a["city"])
                        or postal != a["zip"][:5]
                    ):
                        continue
                    hh = (
                        ga.hh_match(a, agencies)
                        if r["type"] == "GROUP" and "251E00000X" in tax.split()
                        else None
                    )
                    matches[n].append(
                        {
                            "index": idx,
                            "address": j,
                            "kind": r["type"],
                            "plans": sorted(ps),
                            "old": n in old,
                            "new": n in new,
                            "county": county,
                            "postal": postal,
                            "tax": tax,
                            "organization": org,
                            "street": a["address"],
                            "ccn": hh["cms_certification_number_ccn"] if hh else None,
                            "services": sorted(ga.supported(hh)) if hh else [],
                        }
                    )
            require(raw.sha.hexdigest() == pin, "Roster hash")
    return {
        "old": OLD,
        "new": NEW,
        "stats": stats,
        "roster": pin,
        "agency": ga.HH_SHA,
        "sites": matches,
        "npi_counts": [len(old), len(new), len(old & new)],
        "plans": sorted(plans),
    }


if __name__ == "__main__":
    os.umask(0o077)
    data = project()
    p = OUT / "projection.json"
    with p.open("x") as f:
        json.dump(data, f, sort_keys=True)
    print(digest(p), data["stats"], data["npi_counts"], len(data["sites"]))
