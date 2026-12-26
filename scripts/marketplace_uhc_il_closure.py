"""Review Illinois clinical group exposure to the West Suburban closure notice."""

import csv
import json
import re
import tempfile
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.broad_roster import ROLES
from scripts.marketplace_hospital_counties import INPUTS, NPPES
from scripts.national_batch import OUT
from scripts.national_breadth import STAGE
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SOURCE = "e30e12e02ac61cd11ff310a45d28dbabccb0ffafc2c1d0eb9f76afa5d5ab5602"
NOTICE = "https://www.cms.gov/files/document/illinois-west-suburban-medical-center-9-15-2026-pdf.pdf"


def at_site(street, city, state, postal):
    return (city, state, postal[:5]) == ("OAK PARK", "IL", "60302") and bool(
        re.fullmatch(r"3 ERIE (?:CT|COURT)(?: (?:STE|SUITE) \w+)?", street)
    )


def locations(wanted):
    require(hashfile(NPPES) == INPUTS[NPPES], "NPPES drift")
    keys = {n.encode() for n in wanted}
    with ZipFile(NPPES) as z:
        (name,) = [
            p for p in z.namelist() if re.fullmatch(r"npidata_pfile_\d+-\d+.csv", p)
        ]
        with z.open(name) as f:
            for line in f:
                key = line[1:11]
                if key in keys:
                    row = next(csv.reader([line.decode()]))
                    require(not row[39] and key == row[0].encode(), "NPI drift")
                    keys.remove(key)
                    yield row[0], at_site(row[28], row[30], row[31], row[32])
                    if not keys:
                        return
    require(not keys, "Missing address")


def review(d):
    q = d.execute
    q(
        """create temp table target as select code,role,cents[1] cents from read_parquet(?) where county='17031' and provider_id=1499
        and network='231af5072289b71d3400' and sources=[?] and modifier='' and len(cents)=1 and basis='negotiated'
        and scope='single network'""",
        [str(STAGE / "IL/prices.parquet"), SOURCE],
    )
    require(q("select count(*) from target").fetchone() == (627,), "Release drift")
    q(
        """create temp table panel as select distinct provider_group_id,npi,kind,tax from read_parquet(?) a join read_parquet(?) r using(npi)
       where county='17031' and state='IL' and business_name='VHS WEST SUBURBAN MEDICAL CENTER'""",
        [str(OUT / SOURCE / "providers.parquet"), str(REG / "registry.parquet")],
    )
    q("create temp table location(npi varchar,site boolean)")
    d.executemany(
        "insert into location values(?,?)",
        list(locations([n for (n,) in q("select distinct npi from panel").fetchall()])),
    )
    q("create temp table prefixes(role varchar,prefix varchar)")
    d.executemany(
        "insert into prefixes values(?,?)",
        [
            (role, k)
            for (role,) in q("select distinct role from target").fetchall()
            for k in ROLES[role]
        ],
    )
    q("""create temp table clinicians as select distinct provider_group_id,npi,role,site from
       (select *,unnest(string_split(tax,' ')) specialty from panel where kind='1')
       join location using(npi) join prefixes on starts_with(specialty,prefix)""")
    q(
        """create temp table refs as select * from read_parquet(?) semi join panel using(provider_group_id)""",
        [str(OUT / SOURCE / "rate_providers.parquet")],
    )
    q(
        """create temp table possible as select distinct provider_group_id,code,cents,role from read_parquet(?) r
       join refs using(rate_group_id) join target on code=billing_code and abs(negotiated_rate*100-cents)<0.000001
       where billing_class='professional' and modifiers='' and negotiated_type='negotiated'""",
        [str(OUT / SOURCE / "rates.parquet")],
    )
    q("""create temp table exposure as select code,role,cents,
        count(distinct npi) filter(site) at_site,count(distinct npi) filter(not site) elsewhere
        from target left join possible using(code,role,cents) left join clinicians using(provider_group_id,role)
        group by all""")
    counts = q(
        "select at_site>0,elsewhere>0,count(*) from exposure group by all order by all"
    ).fetchall()
    print(counts)
    with reservation(5_000_000):
        out = Path(
            tempfile.mkdtemp(
                prefix="il-clinician-review-",
                dir=data_directory(ROOT / "reports/national-discovery"),
            )
        )
        dest = out / "review.parquet"
        q("copy (from exposure order by all) to ? (compression zstd)", [str(dest)])
        (out / "evidence.json").write_text(
            json.dumps(
                {
                    "source": SOURCE,
                    "county": "17031",
                    "provider_id": 1499,
                    "network": "231af5072289b71d3400",
                    "notice": NOTICE,
                    "effective": "2026-09-30",
                    "nppes": INPUTS[NPPES],
                    "columns": ["at_site", "elsewhere", "rows"],
                    "counts": counts,
                    "hash": hashfile(dest),
                    "scope": "Possible professional NPI exposure, not proof of a service location or an active contract.",
                },
                indent=2,
            )
        )
        print(out)


if __name__ == "__main__":
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "2GB", "max_temp_directory_size": "0GB"}
    ) as db:
        review(db)
