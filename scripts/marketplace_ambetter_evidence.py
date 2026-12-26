"""Extend the private participation dataset with scoped Kentucky product evidence."""

import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_release import scanner
from scripts.marketplace_extensions import validate_files
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

NETWORK = "72001:KYN001:2027"
REVIEW = "b358d60cfeafa29334541261096c8887840b815c8c9da78de2190b81ecb63e27"
MAPPING = "3f8425e783b0b682acd4ae1d0e803a5783085412bd8cd56494fe8f409a799a11"


def review_inputs(folder, mapping):
    require(
        hashfile(folder / "evidence.json") == REVIEW and hashfile(mapping) == MAPPING,
        "Unexpected Kentucky evidence",
    )
    info = json.loads((folder / "evidence.json").read_bytes())
    validate_files(folder, info["files"])
    with mapping.open(newline="") as f:
        keys = {
            (r["hios_id"], c)
            for r in csv.DictReader(f)
            if r["issuer"] == "72001"
            and r["network"] == "KYN001"
            and r["service_area"] == "KYS001"
            and r["exchange"] == "Both"
            and r["published"] == "Yes"
            and r["year"] == "2027"
            for c in r["counties"].split()
        }
    require(len(keys) == 2376, "Incomplete Kentucky geography")
    return info, keys


def build(base, folder, mapping):
    info, keys = review_inputs(folder, mapping)
    require(
        hashfile(base / "manifest.json")
        == "a7f6a44ac07fd17f294d32bf932423381c916b6fca9bba4b6523485b5b294510",
        "Base evidence changed",
    )
    meta = json.loads((base / "manifest.json").read_bytes())
    with (
        reservation(500000000) as root,
        duckdb.connect(config={"threads": 2, "max_temp_directory_size": "0GB"}) as d,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="participation-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        for state, details in meta["states"].items():
            dst = data_directory(out / state) / "participation.parquet"
            shutil.copyfile(base / state / dst.name, dst)
            require(hashfile(dst) == details["sha256"], "Invalid base")
        for name in ["identity_map", "evidence", "units"]:
            d.read_parquet(str(folder / (name + ".parquet"))).create_view(name)
        d.read_parquet(str(Path(meta["inputs"][0]) / "basket.parquet")).create_view(
            "basket"
        )
        q = d.execute
        q(
            """create table matched as select distinct 'KY' as state,2027 as "year",e.county,e.plan_id,? as network,e.code,i.provider,i.city,e.negotiated_type as basis,e.role,e.modifiers as modifier,e.cents,e.snapshot,e.as_of as directory_date,e.source_sha,e.billing_class,e.setting,'product' as disclosure_level,e.expires as expiration_date,e.service_codes
            from evidence e join identity_map i using(county,provider_id) semi join basket using(code)
            where e.network='KYN001' and e.snapshot='2026-12-02' and e.as_of='2026-12-11' and e.expires='9999-12-31'
            and e.source_sha=? and e.billing_class='professional' and e.setting='outpatient' and e.negotiation_arrangement='ffs' and e.negotiated_type='negotiated' and e.modifiers='' and e.cents>0""",
            [NETWORK, info["sha256"]],
        )
        require(
            set(q("select distinct plan_id,county from matched").fetchall()) <= keys,
            "Outside state map",
        )
        require(
            q("select count(*),count(distinct npi) from evidence").fetchone()
            == (52096, 813),
            "Raw evidence scope",
        )
        scan = scanner()
        for row in q("select distinct provider,city,role from matched").fetchall():
            for field in row:
                scan.string(field)
        cur = q(
            """select disclosure_level,billing_class,basis,count(*) price_links,count(distinct plan_id) plans,count(distinct (plan_id,county)) offerings,count(distinct (plan_id,county,code)) services from matched group by all"""
        )
        stats = [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
        print(stats)
        require(
            len(stats) == 1
            and [stats[0][k] for k in ("plans", "offerings", "services")]
            == [22, 1100, 9658],
            "Scope changed",
        )
        dest = data_directory(out / "KY") / "participation.parquet"
        q(
            "copy (from matched order by code,network,county,plan_id,provider,city,role,cents) to ? (compression zstd)",
            [str(dest)],
        )
        meta["states"]["KY"] = {"stats": stats, "sha256": hashfile(dest)}
        meta["ky_review"] = [str(folder), str(mapping)]
        (out / "manifest.json").write_text(json.dumps(meta, indent=2))
        print(out)


KY_SHA = "36e83f1f619e54a7e475e314f5d64e45fed6778314f1cbde5c8fe3ae405da536"


def apply(db):
    prior = db.execute(
        "select version from imported where name='participation'"
    ).fetchone()
    if not prior:
        return
    base = Path(prior[0])
    meta = json.loads((base / "manifest.json").read_bytes())
    if "KY" not in meta["states"]:
        return
    folder, mapping = map(Path, meta["ky_review"])
    info, keys = review_inputs(folder, mapping)
    require(
        keys
        == set(
            db.execute(
                "select plan,county from offering where state='KY' and issuer='72001'"
            )
        ),
        "Kentucky cross-check",
    )
    require(
        hashfile(base / "KY/participation.parquet") == KY_SHA, "Kentucky evidence drift"
    )
    with (
        db,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d,
    ):
        rows = d.execute(
            """select plan_id,county,count(distinct code) filter(practices>=3)
            from read_parquet(?) group by 1,2""",
            [str(folder / "units.parquet")],
        ).fetchall()
        expected = {(p, c) for p, c, _ in rows}
        require(
            len(expected) == 1100
            and expected <= keys
            and expected
            == set(
                db.execute(
                    "select distinct plan,county from product_unit where state='KY' and network=? and sha=?",
                    (NETWORK, info["sha256"]),
                )
            ),
            "Kentucky offerings",
        )
        for pid, c, choices in rows:
            db.execute(
                "update offering set network=?,basis='inferred product match' where plan=? and county=?",
                (NETWORK, pid, c),
            )
            db.execute(
                "update official_supply set choices=? where plan=? and county=?",
                (choices, pid, c),
            )
            db.execute(
                "insert into supply_route values(?,?,?,'inferred product match',?)",
                (pid, c, NETWORK, info["sha256"]),
            )
            db.execute(
                "insert or ignore into contribution values('supplemental_inferred',?,'discovery',?)",
                (pid + "/" + c, MAPPING),
            )
        db.execute(
            "update catalog set network=?,basis='inferred product match' where year=2027 and plan in (select plan from product_unit where state='KY')",
            (NETWORK,),
        )


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
