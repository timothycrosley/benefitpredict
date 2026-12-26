"""Subtract independently reproduced conflicts from a pinned private evidence build."""

import json
import shutil
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_rate_overlap import BASE, SCREENED
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PARENT = BASE.parent / "participation-3r17ayzc"
REPORTS = ROOT / "reports/national-discovery"
BLOCKS = {
    "TX": [
        (
            "bcbstx-conflict-BFT-8icrp7fg/rejected.parquet",
            "2a9772400f2690828dd7d1bbed71331700cff371859b638a219163ede96f0bdf",
        ),
        (
            "bcbstx-conflict-BAV-e50ckpsm/rejected.parquet",
            "2ce867922956871d171049a2f1704f3a7e1acb80903f74c11d7827e1d9fa77e4",
        ),
    ],
}


BLOCKS.setdefault("VA", []).append(
    (
        "oscar-overlap-1zj_ifnk/VA/rejected.parquet",
        "fbb14130e5e94110ecad61652d58bdd42d08e4a81644229b34d2e347279f061a",
    )
)
BLOCKS.setdefault("IL", []).append(
    (
        "oscar-overlap-1zj_ifnk/IL/rejected.parquet",
        "49b8ea75b00747e0517861460f03cab3ae71b82ab0976b93fe49eb475132542c",
    )
)
BLOCKS.setdefault("TX", []).append(
    (
        "oscar-overlap-1zj_ifnk/TX/rejected.parquet",
        "6a3554afed403b1652109baa3418aa097839061852d66ec0457d49cfc33fd3f1",
    )
)


def subtract(d, original, blocks, dst, *, fee=False):
    d.read_parquet(str(original)).create_view("original", replace=True)
    d.read_parquet([str(p) for p in blocks]).create_view("blocked", replace=True)
    fields = d.table("original").columns
    require(fields == d.table("blocked").columns, "Mismatched rejection schema")
    require(
        not d.execute(
            """from blocked where disclosure_level is distinct from ? or
        billing_class is distinct from 'professional' or basis is distinct from ? limit 1""",
            ["plan", "fee schedule"] if fee else ["product", "negotiated"],
        ).fetchall(),
        "Unexpected scope",
    )
    match = " and ".join(f'o."{k}" is not distinct from b."{k}"' for k in fields)
    expected = d.execute(
        "select (select count(*) from original)-(select count(*) from blocked)"
    ).fetchall()[0][0]
    require(
        not d.execute(
            "select 1 from blocked group by "
            + ",".join(f'"{k}"' for k in fields)
            + " having count(*)>1 limit 1"
        ).fetchall(),
        "Duplicate rejection",
    )
    d.execute(
        f"""copy (select o.* from original o anti join blocked b on {match}) to ? (format parquet,compression zstd)""",
        [str(dst)],
    )
    stats = d.execute(
        """select disclosure_level,billing_class,basis,count(*) price_links,count(distinct plan_id) plans,
        count(distinct(plan_id,county)) offerings,count(distinct(plan_id,county,code)) services from read_parquet(?) group by all order by all""",
        [str(dst)],
    )
    names = [col[0] for col in stats.description]
    rows = [dict(zip(names, r)) for r in stats.fetchall()]
    require(
        sum(r["price_links"] for r in rows) == expected
        and not d.execute(
            f"select 1 from blocked b anti join original o on {match} limit 1"
        ).fetchall(),
        "Rejection outside parent",
    )
    return rows


def build():
    src = PARENT / "manifest.json"
    require(hashfile(src) == SCREENED, "Changed parent")
    m = json.loads(src.read_bytes())
    with (
        reservation(500_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "2500MB",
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
            require(hashfile(old) == meta["sha256"], "Changed state")
            if state not in BLOCKS:
                shutil.copyfile(old, dst)
                continue
            blocks = []
            for name, pin in BLOCKS[state]:
                file = REPORTS / name
                require(hashfile(file) == pin, "Rejection changed")
                blocks.append(file)
            stats = subtract(d, old, blocks, dst)
            meta.update(sha256=hashfile(dst), stats=stats)
            for network, n in d.execute(
                "select network,count(*) from blocked group by network order by network"
            ).fetchall():
                m["overlap_review"][state + "-" + network] = {
                    "network": network,
                    "withheld_links": n,
                }
                print(state, network, n, flush=True)
        m.update(rejections=BLOCKS, screened_parent=SCREENED)
        file = out / "manifest.json"
        file.write_text(json.dumps(m, indent=2) + "\n")
        print(out, hashfile(file))


if __name__ == "__main__":
    build()
