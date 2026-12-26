"""Check held Rockdale terms across the biller's entire retained GA roster."""

import json
import os

import duckdb

from scripts.discovery_centene_compare import agrees
from scripts.discovery_centene_ranges import (
    ADDRESSES,
    DIR,
    PROOF,
    digest,
    load,
    require,
    run,
)
from scripts.discovery_centene_raw import scan


def verify(db):
    ranges = run({"30013"}, abbreviations=True)
    data = load(DIR / "dac.json.gz", PROOF)["primary"]
    rows = {
        x["primary_index"]: x
        for x in ranges["links"]
        if x["suite_consistent"]
        and x["county"] == "13247"
        and data[x["primary_index"]]["term"]["business_name"]
        == "Rockdale Family Practice PC"
    }
    links = {i: data[i] for i in rows}
    ns = sorted({s["site"]["npi"] for s in links.values()})
    codes = sorted({s["term"]["billing_code"] for s in links.values()})
    require(len(ns) == 3 and len(codes) == 7 and len(rows) == 42, "Site drift")
    meta = load(DIR / "addresses.json.gz", ADDRESSES)["panels"]["Premier"]
    d = meta["source"]
    db.execute(
        f"""create temp table all_providers as select provider_group_id, npi,replace(tin,'-','') bill from '{d}/providers.parquet'"""
    )
    db.execute(
        "create temp table bills as select distinct bill from all_providers where npi in (select unnest(?))",
        [ns],
    )
    require(
        db.execute("select count(*),min(length(bill)) from bills").fetchone() == (1, 9),
        "Competing biller",
    )
    db.execute(
        "create temp table others as select distinct provider_group_id from all_providers join bills using(bill)"
    )
    cur = db.execute(
        f"""select distinct billing_code,provider_group_id,rate_group_id,service_codes,modifiers,billing_class,setting,expiration_date
        from others join '{d}/rate_providers.parquet' using(provider_group_id)
        join '{d}/rates.parquet' using(rate_group_id)
        where billing_code_type='CPT' and billing_code in (select unnest(?)) order by all""",
        [codes],
    )
    peers = [dict(zip([a[0] for a in cur.description], r)) for r in cur.fetchall()]
    for s in links.values():
        t = s["term"]
        eligible = [
            r
            for r in peers
            if r["billing_code"] == t["billing_code"]
            and r["billing_class"] == "professional"
            and not r["modifiers"]
            and (not r["service_codes"] or "11" in r["service_codes"].split(","))
        ]
        require(
            len(eligible) == 1 and all(eligible[0][k] == t[k] for k in eligible[0]),
            "Peer terms",
        )
    proof = scan(db, meta, links)
    matches = [i for i in links if agrees(proof["proof"][i], links[i]["term"])]
    return {
        "proof": proof,
        "matches": matches,
        "rows": rows,
        "peer_rows": peers,
        "geo": ranges["geo"],
        "files": ranges["files"],
        "primary": PROOF,
        "scope": "Prior product only. No service capability, age eligibility, plan association or modifier transfer. Three clinicians share a billing organization. Preserve all holds.",
    }


if __name__ == "__main__":
    os.umask(0o077)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "175MB", "temp_directory": ""}
    ) as db:
        result = verify(db)
    p = DIR / "rockdale.json"
    with p.open("x") as f:
        json.dump(result, f, sort_keys=True, indent=2)
    print(digest(p), len(result["matches"]), len(result["peer_rows"]))
