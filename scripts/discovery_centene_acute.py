"""Private Centene acute care provider projection. One pass per retained state."""

import gzip
import json
import os
from pathlib import Path

import duckdb

from scripts.discovery_centene_geography import CENTENE, DEST, FOLDERS, PINS
from scripts.discovery_rates import digest, require

OUT = Path("build/discovery-census/centene-acute")
STREET = OUT.parent / "street.json"
TYPED = {
    "MS": "68b18276ba635ed13c0c421345d68e3bd6e2fcb6ffa5a85d261f6919ecfcb159",
    "MO": "80670322275162062ecfc346f66f4a6f2cf66f4bf28d460de3797e157555174d",
    "TN": "3ac58bf7a42ba21c3f72b3f989f746e42962f1985d7d5fda966ddc90085bbb4c",
    "KS": "a27cc02390dbb518016f87ff6332b77fec22b5265b3631cce17626694ecf1778",
    "IN": "af46a839df85952309422d12707cd01d9fc70354bff8825ab743e2361df0631b",
}


def inputs():
    f = CENTENE / "manifest.json"
    require(
        digest(f) == PINS[f]
        and digest(STREET)
        == "e29323f637df5ee48ad56ae86285d0d32b4a227a4574104b53f24fa28372dfde",
        "Directory change",
    )
    sites = CENTENE / "sites.jsonl.gz"
    require(digest(sites) == json.loads(f.read_bytes())["subset_sha256"], "Site change")
    with gzip.open(sites) as records:
        return [json.loads(r) for r in records], json.loads(STREET.read_bytes())[
            "clinicians"
        ]


def source(st):
    _, folder, pin = FOLDERS[st]
    f = DEST / folder / "evidence.json"
    require(digest(f) == pin, "Panel change")
    panel = json.loads(f.read_bytes())
    path = Path(panel["source"])
    m = path / "evidence.json"
    require(digest(m) == TYPED[st], "Typed metadata change")
    data = json.loads(m.read_bytes())
    require(data["inputs"]["digest"] == panel["sha256"], "Source mismatch")
    return path, data["hashes"]


def project(db, path, ids, dest):
    require(not dest.exists(), "Use a new destination")
    db.execute(
        """create temp table scoped as select provider_group_id,trim(business_name) business_name,tin_type,replace(tin,'-','') bill,
 case when npi in (from unnest(?)) then npi end npi,count(*) row_count
 from read_parquet(?) group by 1,2,3,4,5""",
        [ids, str(path)],
    )
    db.execute(
        """create temp table bills as select bill,row_number() over(order by bill) as billing_key from (select distinct bill from scoped where npi is not null)"""
    )
    db.execute(
        """copy (select provider_group_id,business_name,tin_type,npi,billing_key,
 coalesce(tin_type='ein' and regexp_full_match(s.bill,'[0-9]{9}') and s.bill<>'000000000',false) as valid,sum(row_count)::bigint members
 from scoped s join bills b on s.bill is not distinct from b.bill group by all order by all) to ? (format parquet,compression zstd)""",
        [str(dest)],
    )


def run():
    os.umask(0o077)
    sites, people = inputs()
    OUT.mkdir(exist_ok=True, mode=0o700)
    result = {}
    for st in FOLDERS:
        path, hashes = source(st)
        ids = sorted(
            {r["npi"] for r in sites + people if r["state"] == st and r["npi"]}
        )
        dest = OUT / (st + ".parquet")
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "225MB",
                "preserve_insertion_order": False,
                "temp_directory": "",
            }
        ) as db:
            project(db, path / "providers.parquet", ids, dest)
        result[st] = {
            "panel": str(path),
            "declared_source_hashes": hashes,
            "sha256": digest(dest),
            "targets": len(ids),
        }
        print(st, dest.stat().st_size, flush=True)
    with (OUT / "index.json").open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True)


if __name__ == "__main__":
    run()
