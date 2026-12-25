"""Horizon NJ bounded local panel leads. No direct rate or enrollment inference."""

import argparse
import gzip
import hashlib
import io
import json
import re
from collections import Counter
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import ROLES, wa
from scripts.discovery_fhcp import REGISTRY_SHA
from scripts.discovery_horizon_codes import SUFFIX_SHA
from scripts.discovery_ky import digest, require

PINS = {
    "MCEX": "d162ec4981c6623191dd8a43043d50e2509b24bfcca45c34cbedf2abaaa6cfb4",
    "OMT1": "3c60e747a046ec900b6f598f1451beb679939370221d54019b19610854c21dc0",
    "OMT2": "ed8b9e3d3e99d344e481ea1c16fda87c5cae5eb0ff194ed24e5af71f8f415915",
}
CODES = ("99203", "99213", "93000", "90837", "90791", "90834", "99395")
LIMIT = 2_000_000


def groups(data, panel):
    """Only use complete provider references in an intentionally truncated prefix."""
    try:
        for g in ijson.items(io.BytesIO(data), "provider_references.item"):
            require(g["network_name"] == [panel], "Check mixed panel")
            (office,) = g["provider_groups"]
            yield g["provider_group_id"], office
    except ijson.IncompleteJSONError as exc:
        require("premature EOF" in str(exc), "Unexpected malformed reference")


def sample(db, root, label, details):
    sha = details["inventory_sha256"]
    src = root / "archive/blobs" / sha[:2] / (sha + ".gz")
    with gzip.open(src, "rb") as f:
        data = f.read(LIMIT)
    require(hashlib.sha256(data).hexdigest() == PINS[label], "Changed sample")
    accepted = {}
    types = Counter()
    for gid, office in groups(data, details["sample_network"]):
        tin = office["tin"]
        types[tin["type"]] += 1
        if (
            tin["type"] == "ein"
            and re.fullmatch(r"\d{2}-\d{7}", tin["value"])
            and len(tin.get("business_name", "").strip()) > 2
        ):
            require(gid not in accepted, "Duplicate provider group")
            accepted[gid] = ("t" + tin["value"].replace("-", ""), set(office["npi"]))
    normalized = root / "normalized/national-20261220" / sha / "providers.parquet"
    compact = root / "compact/national-practices-20261220-both/NJ" / (sha + ".parquet")
    require(digest(compact) == details["compact_sha256"], "Changed practice input")
    q = db.execute
    q(
        """create or replace temp table terms as select distinct org,county,upper(trim(city)) city,code,role,cents
        from read_parquet(?) where code in (from unnest(?)) and basis='negotiated' and modifier='' and cents>=20
        qualify min(cents) over(partition by org,county,code)=max(cents) over(partition by org,county,code)""",
        [str(compact), list(CODES)],
    )
    q(
        """create or replace temp table members as
        select distinct provider_group_id,'t'||replace(tin,'-','') org,npi
        from read_parquet(?) where provider_group_id in (from unnest(?))
        and regexp_full_match(npi,'1[0-9]{9}')""",
        [str(normalized), list(accepted)],
    )
    q("""create or replace temp table scoped as select distinct provider_group_id,org,npi,county,city,code,role,cents
        from (select provider_group_id,org,npi,county,city,code,role,cents,unnest(string_split(tax,' ')) spec
        from (select distinct npi,county,upper(trim(city)) city,tax from local) r
        join members using(npi) join terms using(org,city,county)) join permitted using(role,code)
        where starts_with(spec,prefix)""")
    for gid, org, npi in q(
        "select distinct provider_group_id,org,npi from scoped"
    ).fetchall():
        raw_org, npis = accepted[gid]
        require(raw_org == org and int(npi) in npis, "No exact raw triple")
    q(
        "insert into candidates select distinct ?,org,npi,county,city,code,role,cents from scoped",
        [label],
    )
    stats = [
        {
            "code": c,
            "role": r,
            "counties": n,
            "three_org_counties": m,
            "npis": p,
            "orgs": o,
            "groups": g,
        }
        for c, r, n, m, p, o, g in q("""select code,role,count(distinct county),count(distinct county) filter(where n>=3),
        count(distinct npi),count(distinct org),count(distinct provider_group_id)
        from (select *,count(distinct org) over(partition by county,code,role) n from scoped)
        group by all order by 1,2""").fetchall()
    ]
    return {
        "network_name": details["sample_network"],
        "complete_group_types": types,
        "typed_groups_checked": len(accepted),
        "sample_sha256": PINS[label],
        "leads": stats,
    }


def run(root, folder):
    path = folder / "review.json"
    require(digest(path) == SUFFIX_SHA, "Updated identity review")
    files = json.loads(path.read_bytes())["files"]
    registry = root / "staging/national-providers-20261220/registry.parquet"
    require(digest(registry) == REGISTRY_SHA, "Registry changed")
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "145MB",
            "temp_directory": "",
            "preserve_insertion_order": "false",
        }
    ) as db:
        db.execute(
            "create temp table local as select npi,county,city,tax from read_parquet(?) where state='NJ' and kind='1' and starts_with(county,'34')",
            [str(registry)],
        )
        db.execute(
            "create temp table permitted(code varchar,role varchar,prefix varchar)"
        )
        db.executemany(
            "insert into permitted values (?,?,?)",
            [
                (c, r, p)
                for c in CODES
                for r, m, _ in wa.rules("CPT", c)
                if not m
                for p in ROLES[r]
            ],
        )
        db.execute(
            "create temp table candidates(panel varchar,org varchar,npi varchar,county varchar,city varchar,code varchar,role varchar,cents bigint)"
        )
        results = {k: sample(db, root, k, files[k]) for k in PINS}
        overlaps = db.execute("""select a.panel,b.panel,count(*),count(*) filter(where a.cents=b.cents) from candidates a join candidates b
            using(org,npi,county,city,code,role) where a.panel<b.panel group by all order by 1,2""").fetchall()
    return {
        "source": SUFFIX_SHA,
        "registry": REGISTRY_SHA,
        "prefix_bytes": LIMIT,
        "results": results,
        "same_org_npi_county_city_code_role": [
            {"panels": [a, b], "keys": n, "equal_amount": e} for a, b, n, e in overlaps
        ],
        "warning": "Compact practice association only. Missing provider-group-to-rate and 2027 directory confirmation.",
        "new_prices": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", type=Path)
    print(json.dumps(run(**vars(parser.parse_args())), sort_keys=True, indent=2))
