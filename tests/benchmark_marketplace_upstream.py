"""Compare legacy and scoped filters on private rate/group metadata only.

PYTHONPATH=.:src .venv/bin/python -B tests/benchmark_marketplace_upstream.py
Counts referenced (file,group,code), never provider, billing, listing or price credit.
These legacy extractions predate the current route gates. Unresolved references,
original conditions, identity and participation remain unverified.
"""

import json
import os
import tempfile
from collections import Counter
from pathlib import Path

import duckdb

from scripts.marketplace_basket import basket
from scripts.marketplace_billing_bundle import _office_scope
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

READER = "c9db40ae597588ba7e4acddb9c6f7dc638ed1cb3a172097b98cb3d17248de7f2"


def compare(d, path, codes):
    audit = json.loads((path / "audit.json").read_bytes())
    require(audit["route"]["digest"] == path.name, "Wrong extraction")
    for name, table in [("rates", "terms"), ("rate_providers", "refs")]:
        file = path / (name + ".parquet")
        require(hashfile(file) == audit["hashes"][file.name], "Projection changed")
        d.read_parquet(str(file)).create_view(table)
    _office_scope(d, codes)
    scopes = dict(
        d.execute(
            "select office_status,count(*) from office_scope group by all"
        ).fetchall()
    )
    result = d.execute("""
        with terms_by_group as (
           select provider_group_id,billing_code,
               count(distinct (negotiated_rate,negotiated_type)) filter(office_status='office')=1
               and bool_and(office_status not in ('unknown_scope','unsupported_terms')) as scoped,
               bool_or(office_status='other_pos') other_pos,
               bool_or(office_status='institutional') institution,
               bool_or(office_status='unknown_scope') unresolved,
               bool_or(office_status='office') any_office,
               bool_and(coalesce(negotiation_arrangement='ffs' and setting in ('outpatient','both')
                 and negotiated_type in ('negotiated','fee schedule')
                 and billing_class='professional' and modifiers=''
                 and list_contains(string_split(service_codes,','),'11')
                 and isfinite(negotiated_rate) and negotiated_rate>=0.20
                 and abs(round(negotiated_rate*100)-negotiated_rate*100)<0.000001
                 and try_cast(expiration_date as date)>=current_date
                 and regexp_full_match(expiration_date,'[0-9]{4}-[0-9]{2}-[0-9]{2}')
                 and billing_code_type in ('CPT','HCPCS'),false)) filter(coalesce(modifiers,'')='')
               and count(distinct(negotiated_rate,negotiated_type)) filter(coalesce(modifiers,'')='')=1 as legacy
           from office_scope join refs using(rate_group_id)
           group by all
        )
        select count(*) as file_group_codes,countif(legacy) as legacy_pass,countif(scoped) as scoped_pass,
               countif(scoped and not legacy) as newly_screenable,
               countif(scoped and not legacy and other_pos) as disjoint_pos,
               countif(scoped and not legacy and institution) as separate_institutional,
               countif(legacy and not scoped) as newly_held,
               countif(any_office and unresolved) as ambiguous_siblings
        from terms_by_group
    """)
    return {
        "state": audit["route"]["state"],
        "digest": path.name,
        "scope_rows": scopes,
        "counts": dict(
            zip([x[0] for x in result.description], result.fetchall()[0], strict=True)
        ),
    }


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    codes = sorted(
        {r[0] for r in basket() if len(r[0]) == 5 and not r[0].startswith("D")}
    )
    with reservation(500000) as root:
        base = root / "normalized/national-coverage"
        folders = sorted(
            f.parent
            for label in ("billing", "billing-batch")
            for f in (base / label / READER).glob("*/audit.json")
        )
        size = sum(
            (p / f).stat().st_size
            for p in folders
            for f in ("rates.parquet", "rate_providers.parquet", "audit.json")
        )
        require(len(folders) == 50 and size < 37_000_000, "Unexpected metadata volume")
        rows = []
        totals = Counter()
        for p in folders:
            with duckdb.connect(
                config={
                    "threads": 1,
                    "max_temp_directory_size": "0GB",
                    "memory_limit": "135MB",
                }
            ) as d:
                day = str(d.execute("select current_date").fetchall()[0][0])
                row = compare(d, p, codes)
                row["as_of"] = day
                rows.append(row)
                totals.update(row["counts"])
        out = (
            Path(
                tempfile.mkdtemp(
                    prefix="upstream-office-",
                    dir=data_directory(
                        root / "reports/national-coordination/integration"
                    ),
                )
            )
            / "review.json"
        )
        out.write_text(
            json.dumps(
                {
                    "private": True,
                    "unit": "digest, provider_group_id, billing_code",
                    "verified_gains": 0,
                    "reader": READER,
                    "legacy_extractions_only": True,
                    "projected_bytes": size,
                    "rows": rows,
                    "totals": totals,
                },
                indent=2,
            )
        )
        print(out, hashfile(out), size, totals)
        print(
            [
                (r["state"], r["digest"][:8], r["counts"]["newly_screenable"])
                for r in rows
                if r["counts"]["newly_screenable"]
            ]
        )


if __name__ == "__main__":
    main()
