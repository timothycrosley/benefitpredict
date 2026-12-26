"""Conditional OMT2-only provider group and POS corroboration using existing local data."""

import argparse
import json
from pathlib import Path

import duckdb

from scripts.broad_roster import ROLES, wa
from scripts.discovery_horizon_panels import (
    CODES,
    PINS,
    REGISTRY_SHA,
    SUFFIX_SHA,
    sample,
)
from scripts.discovery_ky import digest, require


def compare(db):
    q = db.execute
    q(
        """create temp table wanted as select rate_group_id,billing_code as code,round(negotiated_rate*100)::bigint cents,service_codes
            from rates where billing_code_type='CPT' and billing_code in (from unnest(?)) and billing_class='professional'
            and negotiated_type='negotiated' and modifiers='' and list_contains(string_split(service_codes,','),'11')
            and isfinite(negotiated_rate) and negotiated_rate>=0.20 and abs(negotiated_rate*100-round(negotiated_rate*100))<1e-7""",
        [list(CODES)],
    )
    q("""create temp table direct as select distinct provider_group_id,code,cents,service_codes
            from rate_providers join wanted using(rate_group_id) semi join scoped using(provider_group_id)
            qualify min(cents) over(partition by provider_group_id,code)=max(cents) over(partition by provider_group_id,code)""")
    q(
        """create temp table linked as select distinct * from scoped join direct using(provider_group_id,code,cents)"""
    )
    return {
        "eligible_pos_lists": dict(
            q(
                "select service_codes,count(*) from linked group by service_codes"
            ).fetchall()
        ),
        "eligible": q("select count(*) from scoped").fetchone()[0],
        "exact": q(
            "select count(*) from (select distinct * exclude(service_codes) from linked)"
        ).fetchone()[0],
        "county_leads": [
            {
                "county": c,
                "role": r,
                "code": x,
                "groups": n,
                "npis": m,
                "billing_ids": o,
            }
            for c, r, x, n, m, o in q("""select county,role,code,count(distinct provider_group_id),count(distinct npi),count(distinct org)
            from linked group by all order by 1,2,3""").fetchall()
        ],
    }


def run(root, folder):
    path = folder / "review.json"
    require(digest(path) == SUFFIX_SHA, "Updated identity review")
    details = json.loads(path.read_bytes())["files"]["OMT2"]
    src = root / "normalized/national-20261220" / details["inventory_sha256"]
    paths = {k: src / (k + ".parquet") for k in ("rates", "rate_providers")}
    registry = root / "staging/national-providers-20261220/registry.parquet"
    require(digest(registry) == REGISTRY_SHA, "Registry changed")
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "105MB",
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
                for r, m, places in wa.rules("CPT", c)
                if not m and "11" in places
                for p in ROLES[r]
            ],
        )
        db.execute(
            "create temp table candidates(panel varchar,org varchar,npi varchar,county varchar,city varchar,code varchar,role varchar,cents bigint)"
        )
        sample(db, root, "OMT2", details)
        db.execute("drop table members")
        db.execute("drop table local")
        for name, source in paths.items():
            db.read_parquet(str(source)).create_view(name)
        return {
            "source": SUFFIX_SHA,
            "sample_sha256": PINS["OMT2"],
            "normalized_sizes": {k: v.stat().st_size for k, v in paths.items()},
            "conditions": "OMT2 only. Explicit POS 11 among multiple values, professional negotiated unmodified. Setting, expiration, arrangement, 2027 directory not verified.",
            "new_prices": 0,
            **compare(db),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", type=Path)
    print(json.dumps(run(**vars(parser.parse_args())), sort_keys=True, indent=2))
