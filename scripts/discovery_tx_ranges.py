"""TX address review for enrolled clinicians, separate from rate validation."""

import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from scripts.discovery_centene_office import norm, office, roles
from scripts.discovery_centene_office import suite as unit
from scripts.discovery_tiger import locate, suite
from scripts.discovery_tx_dac import BASE, digest, require

DAC_PIN = "3ffc83a726404ae6cb025e4033e3a2dc71007aafbaa3b6a6a6d771b9fb328943"
LEADS = "341993f3586ea52561ca902c4687130283342e846a43017c8b2bdcfbd579fcf7"
FOLDER = Path("build/discovery-census")
PILOT = {"77979", "77995", "77964", "76043", "78580", "79045", "78624"}


def candidates(postals=PILOT):
    p = BASE / "leads.parquet"
    dac = FOLDER / "tx_dac.json"
    require(digest(p) == LEADS and digest(dac) == DAC_PIN, "Changed inputs")
    by = defaultdict(list)
    for d in json.loads(dac.read_bytes())["rows"]:
        by[d["npi"]].append(d)
    sites = defaultdict(list)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "105MB", "temp_directory": ""}
    ) as db:
        cur = db.execute(
            "select * from read_parquet(?) order by postal,street,suite,npi,code,provider_group_id,rate_group_id,role,target",
            [str(p)],
        )
        keys = [x[0] for x in cur.description]
        for row in cur.fetchall():
            s = dict(zip(keys, row))
            if s["postal"] in postals:
                s["as_of"] = str(s["as_of"])
                sites[s["npi"]].append(s)
    for n, rows in sites.items():
        for r in rows:
            if (
                r["accepting"] != "accepting"
                or not r["primary_site"]
                or r["county"]
                or r["role"] != "primary"
            ):
                continue
            b = office(r, by[n])
            if (
                not b
                or norm(b["business"]) != norm(r["business_name"])
                or not suite(r, rows + by[n], unit)
            ):
                continue
            if r["role"] not in roles(
                {"billing_code": r["code"], "service_codes": "11"},
                r["tax"].split(),
                b["specialty"],
            ):
                continue
            yield {"lead": r, "dac_row": b["row"], "specialty": b["specialty"]}


def run(postals=PILOT, blocked=frozenset()):
    rows = [
        x
        for x in candidates(postals)
        if (x["lead"]["npi"], x["lead"]["code"]) not in blocked
    ]
    geo, files = locate({(r["lead"]["postal"], r["lead"]["street"]) for r in rows})
    idx = {(v["postal"], v["street"]): i for i, v in enumerate(geo)}
    keep = []
    for v in rows:
        r = v["lead"]
        i = idx[r["postal"], r["street"]]
        if geo[i]["county"] == r["target"]:
            keep.append({**v, "geo_index": i})
    return {
        "checked": "2026-12-25",
        "source": LEADS,
        "dac": DAC_PIN,
        "files": files,
        "geo": geo,
        "rows": keep,
        "scope": "Accepting registry primary addresses, office role screen only. Rates, plans, setting, all other practice sites, billing schedule conflicts, service capability and age applicability require independent verification. No coverage credit.",
    }


if __name__ == "__main__":
    os.umask(0o077)
    r = run()
    out = FOLDER / "tx-ranges.json"
    with out.open("x") as f:
        json.dump(r, f, sort_keys=True, indent=2)
    print(
        digest(out),
        Counter((x["lead"]["target"], x["lead"]["code"]) for x in r["rows"]),
    )
