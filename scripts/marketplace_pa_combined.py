"""Combine disjoint reviewed Pennsylvania issuer schedules for offline comparison."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_premium_libraries import verified
from scripts.marketplace_upmc_individual import comparison
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def combine(folders):
    keys = set()
    files = []
    filings = {}
    for folder in folders:
        for state, county, pid, _, _ in verified(folder):
            require(
                state == "PA" and (county, pid) not in keys,
                "Unexpected or duplicate PA listing",
            )
            keys.add((county, pid))
        files.append(str(folder / "PA/individual.parquet"))
        filings.update(json.loads((folder / "manifest.json").read_bytes())["filings"])
    with (
        reservation(150000000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="pa-combined-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "PA") / "individual.parquet"
        d.execute(
            "copy (select * from read_parquet(?) order by county,plan_id,age_band) to ? (compression zstd)",
            [files, str(dest)],
        )
        cur = d.execute(
            """select * exclude(age_band,monthly_cents,tobacco_monthly_cents),
           list(monthly_cents order by age_band) as base,list(tobacco_monthly_cents order by age_band) as tobacco
           from read_parquet(?) group by all order by county,plan_id""",
            [str(dest)],
        )
        rows = [
            dict(zip([v[0] for v in cur.description], r, strict=True))
            for r in cur.fetchall()
        ]
        regions = {}
        for row in rows:
            c, p = row["county"], row["plan_id"]
            keys.remove((c, p))
            require(
                regions.setdefault(c, (row["county_name"], row["area"]))
                == (row["county_name"], row["area"])
                and row["source_sha"] == filings[p[:5]]["sha256"]
                and len(row["base"]) == 51,
                "Conflicting area or filing",
            )
        require(not keys, "Incomplete comparison")
        page = out / "index.html"
        page.write_text(comparison(rows, combined=True))
        m = {
            "private": True,
            "individual": {"PA": hashfile(dest)},
            "web": hashfile(page),
            "filings": filings,
            "inputs": [hashfile(f / "manifest.json") for f in folders],
        }
        (out / "manifest.json").write_text(json.dumps(m, indent=2))
        print(out)


if __name__ == "__main__":
    combine(list(map(Path, sys.argv[1:])))
