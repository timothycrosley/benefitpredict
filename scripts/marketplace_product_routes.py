"""Reconstruct regional links and validate every supported product before assigning it."""

import json
from pathlib import Path

import duckdb

from scripts.marketplace_extensions import validate_files
from scripts.marketplace_il_areas import LABEL as IL_LABEL
from scripts.marketplace_regional_product import PRELIMINARY, SPECS, inspect
from scripts.national_release import hashfile
from scripts.national_verify import require


def apply(db):
    prior = db.execute(
        "select version from imported where name='participation'"
    ).fetchone()
    db.execute(
        "create temp table if not exists regional_verified(plan,county,network,sha,primary key(plan,county,network,sha)) without rowid"
    )
    if not prior:
        return
    base = Path(prior[0])
    meta = json.loads((base / "manifest.json").read_bytes())
    with (
        db,
        duckdb.connect(
            config={
                "threads": 2,
                "max_temp_directory_size": "0GB",
                "memory_limit": "2GB",
            }
        ) as d,
    ):
        d.read_parquet(Path(meta["inputs"][0]) / "basket.parquet").create_view("basket")
        db.execute("delete from regional_verified")
        db.execute(
            "create table if not exists regional_checks(panel,inputs,primary key(panel,inputs)) without rowid"
        )
        implementation = [
            hashfile(Path(__file__).with_name(name + ".py"))
            for name in (
                "marketplace_regional_product",
                "marketplace_oscar_tx_virginia",
                "marketplace_ambetter_ky_expand",
                "broad_release",
                "marketplace_product_routes",
            )
        ]
        basket_hash = hashfile(Path(meta["inputs"][0]) / "basket.parquet")
        for key, r in meta.get("regional_reviews", {}).items():
            state = key[:2]
            folder = Path(r["folder"])
            # Only reuse a prior equality proof for byte-identical inputs and code.
            # Current offering identities and routing gates still run on every pass.
            network = r["network"]
            inputs = json.dumps(
                [
                    implementation,
                    basket_hash,
                    r,
                    meta["states"][state]["sha256"],
                    SPECS[key],
                ],
                sort_keys=True,
            )
            if (
                state not in PRELIMINARY
                and db.execute(
                    "select 1 from regional_checks where panel=? and inputs=?",
                    (key, inputs),
                ).fetchone()
            ):
                proof = folder / "evidence.json"
                require(
                    hashfile(proof) == SPECS[key][1] == r["sha256"], "Review changed"
                )
                info = json.loads(proof.read_bytes())
                validate_files(folder, info["files"])
                require(
                    info["network"] == network
                    and info.get("review_key", info.get("panel", info["state"])) == key,
                    "Wrong panel",
                )
                db.execute(
                    "insert into regional_verified select distinct plan,county,network,sha from product_unit where state=? and network=? and sha=?",
                    (state, network, info["sha256"]),
                )
                continue
            st, network, _ = inspect(d, db, folder)
            require(
                st == state
                and network == r["network"]
                and r["sha256"] == SPECS[key][1],
                "Regional manifest mismatch",
            )
            d.read_parquet(base / state / "participation.parquet").create_view(
                "package", replace=True
            )
            require(
                not d.execute(
                    """with observed as (from package where network=? and disclosure_level='product')
             (from observed except all from matched) union all (from matched except all from observed) limit 1""",
                    [network],
                ).fetchone(),
                "Changed regional links",
            )
            db.execute(
                "insert or ignore into regional_checks values(?,?)", (key, inputs)
            )
            db.executemany(
                "insert into regional_verified values(?,?,?,?)",
                d.execute(
                    "select distinct plan_id,county,network,source_sha from matched"
                ).fetchall(),
            )
            if state not in PRELIMINARY:
                continue
            for pid, county, sha in d.execute(
                "select distinct plan_id,county,source_sha from matched"
            ).fetchall():
                require(
                    db.execute(
                        "update offering set network=?,basis='inferred product match' where state=? and plan=? and county=? and prior=? and network is null and services=0",
                        (
                            network,
                            state,
                            pid,
                            county,
                            "issuer service area corroborated by preliminary CMS"
                            if state == "VA"
                            else IL_LABEL
                            if state == "IL"
                            else "missing route",
                        ),
                    ).rowcount
                    == 1,
                    "Conflicting product",
                )
                db.execute(
                    "insert into supply_route values(?,?,?,'inferred product match',?)",
                    (pid, county, network, sha),
                )
                db.execute(
                    "update catalog set network=?,basis='inferred product match' where year=2027 and plan=?",
                    (network, pid),
                )
