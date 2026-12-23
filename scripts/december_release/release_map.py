"""Collect completed upload receipts for the upcoming website. Local only."""

import json
import re
from pathlib import Path

import duckdb

from scripts.national_release import CANDIDATES, VERSION, hashfile, read


def main():
    db = duckdb.connect()
    catalog = Path("/mnt/benefitpredict/staging") / VERSION / "index.json"
    states = {
        s: {"catalog": f"releases/{VERSION}/{s}/catalog.json.gz", "prices": None}
        for s in json.loads(catalog.read_bytes())["states"]
    }
    for file in sorted(
        Path("build").glob("ship-*-??.log"), key=lambda x: x.stat().st_mtime_ns
    ):
        text = file.read_text()
        match = re.search(
            r"Verified R2 (\d+) (releases/marketplace-prices-2026.12.20.([a-f0-9]{16})/([A-Z]{2})/)",
            text,
        )
        if not match:
            continue
        count, prefix, v, state = match.groups()
        rev = re.search(
            r"Verified private staging ([0-9a-f]{40}) " + re.escape(prefix), text
        ).group(1)
        path = CANDIDATES / v / state
        idx = path / "web/index.json"
        if (
            hashfile(idx)[:16] != v
            or int(count) != len(json.loads(idx.read_bytes())["codes"]) + 3
        ):
            raise ValueError(state)
        for name in ("plans", "providers", "prices"):
            db.execute(f"create or replace view {name} as from '{path}/{name}.parquet'")
        breakdown = db.execute(
            """select year,evidence,count(distinct plan_id) from plans semi join prices using(county,network) group by all order by year,evidence"""
        ).fetchall()
        matched = {
            r[0]
            for r in db.execute(
                "select distinct plan_id from plans semi join prices using(county,network) where year=2027"
            ).fetchall()
        }
        filings = [r for r in read("parity20/filings-2027") if r["state"] == state]
        enrollment = sum(int(r["projected_member_months"]) for r in filings)
        eligible = sum(
            int(r["projected_member_months"])
            for r in filings
            if r["hios_id"] in matched
        )
        n, codes, counties = db.execute(
            "select count(*),count(distinct code),count(distinct county) from prices"
        ).fetchone()
        print(
            state, n, codes, counties, breakdown, round(100 * eligible / enrollment, 2)
        )
        states[state].update(
            prices=prefix + "index.json",
            sha256=hashfile(idx),
            private_revision=rev,
            prices_rows=n,
            provider_rows=db.execute("select count(*) from providers").fetchone()[0],
            codes=codes,
            counties=counties,
            plans_by_year_and_evidence=breakdown,
        )
    Path("build/national-release-map.json").write_text(
        json.dumps(
            {
                "catalog_version": VERSION,
                "states": states,
                "WA": "preserved separately",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
