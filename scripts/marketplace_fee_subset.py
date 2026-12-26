"""Screen direct fees separately. Preserve every surviving service's original scope."""

import json
import shutil
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_rate_subset import subtract
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PARENT = ROOT / "staging/national-coverage/participation-2wwlxkg4"
PIN = "71c9c6864680d525e75aeaf180ac447c14ad4e30c989b4fec5b5d49c0c585d8b"
BLOCKS = {
    "TX": [
        [
            "wellpoint-TX-swbij1iw/rejected.parquet",
            "23b3682cd10b3244582874c5f708acba5b3a4fd3385bf0f9c6e4138a37d54990",
        ]
    ],
    "FL": [
        [
            "wellpoint-FL-gty2vc07/rejected.parquet",
            "4cb6101206ed9b28b5f69dfb82392d3161a7439e6228df1e4c1acbd4f8088d43",
        ]
    ],
}


def build():
    path = PARENT / "manifest.json"
    require(hashfile(path) == PIN and BLOCKS, "Missing fee evidence")
    m = json.loads(path.read_bytes())
    m.update(fee_parent=PIN, fee_blocks=BLOCKS)
    with (
        reservation(500_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1800MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="participation-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        for state, meta in m["states"].items():
            old = PARENT / state / "participation.parquet"
            dst = data_directory(out / state) / old.name
            require(hashfile(old) == meta["sha256"], "Package drift")
            if state not in BLOCKS:
                shutil.copyfile(old, dst)
                continue
            blocks = []
            for name, pin in BLOCKS[state]:
                file = ROOT / "reports/national-discovery" / name
                require(hashfile(file) == pin, "Fee rejection drift")
                blocks.append(file)
            stats = subtract(d, old, blocks, dst, fee=True)
            require(
                not d.execute(
                    """select 1 from blocked anti join read_parquet(?)
                using(state,year,plan_id,county,network,code,billing_class,disclosure_level,basis,source_sha)
                limit 1""",
                    [str(dst)],
                ).fetchall(),
                "Fee service requires remeasurement",
            )
            meta.update(sha256=hashfile(dst), stats=stats)
        path = out / "manifest.json"
        path.write_text(json.dumps(m, indent=2) + "\n")
        print(out, hashfile(path))


def reconcile(db, d):
    rows = d.execute("""select state,county,plan_id,network,code,billing_class,basis,source_sha,count(*),
        min(snapshot)::varchar,min(directory_date)::varchar from links
        where year=2027 and disclosure_level='plan' group by all""").fetchall()
    old = {r[:8]: r[8] for r in db.execute("select * from verified_unit")}
    require(
        len(rows) == len(old) and all(0 < r[8] <= old.get(r[:8], 0) for r in rows),
        "Direct unit change",
    )
    db.execute(
        "create temp table verified_recheck as select * from verified_unit limit 0"
    )
    db.executemany("insert into verified_recheck values(?,?,?,?,?,?,?,?,?,?,?)", rows)
    db.execute(
        """create table if not exists fee_overlap_hold as select * from verified_unit limit 0"""
    )
    db.execute("delete from fee_overlap_hold")
    db.execute("""insert into fee_overlap_hold select v.* from verified_unit v join verified_recheck n
        using(state,county,plan,network,code,billing_class,basis,sha) where n.price_links<v.price_links""")
    db.execute("delete from verified_unit")
    db.execute("insert into verified_unit select * from verified_recheck")


if __name__ == "__main__":
    build()
