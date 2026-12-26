"""Verify original emergency and urgent care terms. Keep all private rows local."""

import json
import os

import duckdb

from scripts.discovery_centene_acute import source
from scripts.discovery_centene_compare import same_terms
from scripts.discovery_centene_ed import (
    ACUTE,
    BASE,
    CONFIG,
    digest,
    inspect,
    require,
    sites,
)
from scripts.discovery_centene_raw import scan


def check(db, st, npi, gid, rg, code, pos, system):
    folder, _ = source(st)
    h = json.loads((BASE / "centene_audit.json").read_bytes())["states"][st]
    require(
        folder.name == h["sha256"] and str(folder) == h["source"], "Source mismatch"
    )
    groups = json.loads((folder / "groups.json").read_bytes())
    p = ACUTE / (st + ".parquet")
    rows = db.execute(
        """with p as (select * from read_parquet(?)),
    b as (select distinct billing_key from p where npi=?)
    select distinct provider_group_id,rate_group_id,business_name,negotiated_rate, modifiers, coalesce(npi=? ,false) as target from p join b using(billing_key)
    join read_parquet(?) rp using(provider_group_id) join read_parquet(?) using(rate_group_id)
    where billing_code=? order by all""",
        [
            str(p),
            npi,
            npi,
            str(folder / "rate_providers.parquet"),
            str(folder / "rates.parquet"),
            code,
        ],
    ).fetchall()
    names = {g: name for g, r, name, amt, m, hit in rows if hit}
    links = {
        g: {
            "site": {"npi": npi},
            "term": {
                "provider_group_id": g,
                "billing_code": code,
                "business_name": name,
            },
        }
        for g, name in names.items()
    }
    # Collect every peer group's terms, even where the selected NPI is absent.
    for g, r, name, amt, m, hit in rows:
        links.setdefault(
            g,
            {
                "site": {"npi": "0"},
                "term": {
                    "provider_group_id": g,
                    "billing_code": code,
                    "business_name": name,
                },
            },
        )
    out = scan(
        db,
        dict(h, url=h["disclosure"]),
        links,
        updated=h["last_updated_on"],
        system=system,
    )
    [amt] = {a for g, r, n, a, m, hit in rows if hit and (g, r) == (gid, rg) and not m}
    out["direct_groups"] = sorted(names)
    out["term_checks"] = {
        g: same_terms(
            row,
            {
                "provider_group_id": g,
                "labels": sorted(groups[str(g)]),
                "negotiated_rate": amt,
            },
            pos=pos,
        )
        for g, row in out["proof"].items()
    }
    require(out["proof"][gid]["single_bill"], "Target billing mismatch")
    out["target"] = [gid, rg, code, pos, system]
    print(st, out["term_checks"], out["direct_groups"], flush=True)
    path = ACUTE / (st + "-terms.json")
    with path.open("x") as f:
        json.dump(out, f, indent=2, sort_keys=True)
    print(digest(path), flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    with duckdb.connect(config=CONFIG) as db:
        [(a, name)] = [
            (a, n) for a, n, valid in sites() if valid and a["state"] == "MO"
        ]
        require(inspect(db, a, name) == {"99283": [(2383, 17654)]}, "MO drift")
        check(db, "MO", a["npi"], 2383, 17654, "99283", "23", "CPT")
        check(db, "TN", "1366644361", 3172, 17253, "S9083", "20", "HCPCS")
