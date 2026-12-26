"""Private local address evidence for Centene roster links. Never admits a price.

Use --scan only for a coordinated one-time DAC read. Subsequent runs use the pin.
"""

import argparse
import csv
import io
import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_bcbstx_distance import DAC, DAC_SHA, Hashed
from tests.benchmark_marketplace_bridge_history import MATCHES, PEERS, SHA, h
from tests.benchmark_marketplace_bridge_roster import PIN, B

PEER_PIN = "b57768b36147fa095e9cdd1c7e058c842e52aa751694c6f41684e50e1f07d8bf"
CONFIG = {"threads": 1, "memory_limit": "235MB", "max_temp_directory_size": "0GB"}
FIELDS = [
    "NPI",
    "pri_spec",
    "sec_spec_all",
    "Facility Name",
    "org_pac_id",
    "adr_ln_1",
    "adr_ln_2",
    "ln_2_sprs",
    "City/Town",
    "State",
    "ZIP Code",
    "adrs_id",
]


def scan():
    # Keep the descriptor open and guard both the read identity and the output.
    with h.reservation(0), duckdb.connect(config=CONFIG) as db:
        h.require(
            h.hashfile(MATCHES) == SHA and DAC.stat().st_size == 908990004,
            "Input drift",
        )
        ids = {
            n
            for (n,) in db.execute(
                "select distinct npi from read_parquet(?)", [str(MATCHES)]
            ).fetchall()
        }
        h.require(len(ids) == 112, "Target drift")
        handle = DAC.open("rb")
    rows = []
    with handle:
        stream = Hashed(handle)
        with io.TextIOWrapper(
            io.BufferedReader(stream, 512000), encoding="utf-8-sig", newline=""
        ) as text:
            reader = csv.reader(text)
            header = next(reader)
            cols = [header.index(f) for f in FIELDS]
            h.require(cols[0] == 0, "DAC schema")
            for i, row in enumerate(reader, 2):
                if row and row[0] in ids:
                    h.require(len(rows) < 10000, "Excess rows")
                    rows.append([i, *[row[j] for j in cols]])
        h.require(stream.sha.hexdigest() == DAC_SHA, "DAC drift")
    payload = json.dumps(
        {
            "sha": DAC_SHA,
            "matches": SHA,
            "fields": ["ordinal", *FIELDS],
            "rows": rows,
            "targets": sorted(ids),
            "private": True,
            "credit": 0,
        },
        separators=(",", ":"),
    ).encode()
    h.require(len(payload) < 4_000_000, "Projection size")
    with h.reservation(4_000_000):
        dest = (
            Path(tempfile.mkdtemp(prefix="bridge-dac-", dir=h.data_directory(h.OUT)))
            / "projection.json"
        )
        dest.write_bytes(payload)
        print(dest, h.hashfile(dest), len(rows), len({r[1] for r in rows}))


PROJECTION = h.OUT / "bridge-dac-xdnln135/projection.json"
PROJECTION_PIN = "f08e991226b8c9d827dfeff8c813a0f0209481118936cac7eaa8b839a975a9fb"


def audit(db, root, out):
    from scripts.marketplace_ambetter_ky_secondary import RAW, ZIP_SHA

    meta = h.checked(PEERS / "review.json", PEER_PIN)
    bridge = h.checked(B / "review.json", PIN)
    dac = h.checked(PROJECTION, PROJECTION_PIN)
    h.require(
        meta["bridge"] == PIN
        and h.hashfile(MATCHES) == SHA
        and dac["sha"] == DAC_SHA
        and dac["matches"] == SHA
        and dac["fields"] == ["ordinal", *FIELDS],
        "Reference drift",
    )
    for folder, table, source in [(B, "orig", bridge), (PEERS, "p", meta)]:
        files = []
        for k in meta["panels"]:
            f = folder / (k + ".parquet")
            h.require(h.hashfile(f) == source["panels"][k]["sha"], "Panel drift")
            files.append(str(f))
        db.read_parquet(files, filename=True).create_view(table)
    db.read_parquet(MATCHES).create_view("r")
    q = db.execute
    q("""create temp table dac(ordinal bigint,npi varchar,specialty varchar,secondary varchar,practice varchar,pac varchar,
        line1 varchar,line2 varchar,suppressed varchar,city varchar,state varchar,postal varchar,site varchar)""")
    db.executemany("insert into dac values (?,?,?,?,?,?,?,?,?,?,?,?,?)", dac["rows"])
    h.require(h.hashfile(RAW / "zipcounty") == ZIP_SHA, "ZIP drift")
    q(
        """create temp table geography as select GEOID_ZCTA5_20 postal,list(distinct GEOID_COUNTY_20 order by GEOID_COUNTY_20) counties
       from read_csv(?,all_varchar=true,delim='|',header=true) group by all""",
        [str(RAW / "zipcounty")],
    )
    q(
        """create macro norm(s) as upper(regexp_replace(trim(coalesce(s,'')),' +',' ','g'))"""
    )
    q("""create macro orgname(s) as regexp_replace(upper(s),'[^A-Z0-9]','','g')""")
    q("""create temp table targets as
       with links as (select distinct split_part(split_part(filename,'/',-1),'.',1) panel,plan_id,county,provider_id,org,provider_group_id,role,code,cents,provider
       from orig where not in_alt), assessed as (
       select *,singleton and not bool_or(conflict) over(partition by plan_id,county,code) unopposed from p)
       select distinct r.*,unopposed,singleton,provider,counties,county is distinct from registry_county offcounty
       from r join assessed using(panel,plan_id,county,provider_id,org,provider_group_id,npi,role,code,cents)
       join links using(panel,plan_id,county,provider_id,org,provider_group_id,role,code,cents)
       left join geography using(postal)""")
    h.require(
        q(
            "select count(distinct npi),count(distinct(plan_id,county,code)) filter(unopposed) from targets"
        ).fetchone()
        == (112, 646),
        "Population drift",
    )
    q("""create temp table comparisons as
       with addresses as (select *,count(distinct(state,city,postal,line1,line2,suppressed,pac,site))
         over(partition by npi,orgname(practice)) as sites from dac)
       select t.*,d.ordinal,d.specialty,d.secondary,d.sites,
         d.ordinal is not null present,
         coalesce(orgname(t.provider)=orgname(d.practice) and length(orgname(t.provider))>3,false) business,
         coalesce(t.state=d.state and t.postal=left(d.postal,5) and norm(t.city)=norm(d.city),false) city_zip,
         city_zip and norm(t.street)=norm(d.line1) and regexp_matches(norm(d.line1),'^[0-9]') same_street,
         same_street and norm(t.suite)=norm(d.line2) and norm(d.suppressed)='' and norm(d.site)<>''
          and norm(d.pac)<>'' exact_site,
         exact_site and business and d.sites=1 unique_match,
         coalesce(len(t.counties)=1 and list_contains(t.counties,t.county),false) unique_zcta
       from targets t left join addresses d using(npi)""")
    summary = {}
    for label, test in [
        ("all", "true"),
        ("unopposed", "unopposed"),
        ("offcounty", "unopposed and offcounty"),
        ("compatible", "unopposed and offcounty and compatible"),
        (
            "accepting",
            "unopposed and offcounty and compatible and accepting='accepting'",
        ),
    ]:
        summary[label] = {}
        for key in [
            "true",
            "present",
            "business",
            "city_zip",
            "same_street",
            "exact_site",
            "unique_match",
            "unique_match and unique_zcta",
        ]:
            summary[label][key] = q(
                "select count(distinct npi), count(distinct(plan_id,county)),count(distinct(plan_id,county,code)) from comparisons where "
                + test
                + " and "
                + key
            ).fetchone()
    path = out / "comparison.parquet"
    q(
        "copy (select * from comparisons order by panel,plan_id,county,code,npi,ordinal) to ? (format parquet,compression zstd)",
        [str(path)],
    )
    report = {
        "private": True,
        "credit": 0,
        "registry": SHA,
        "peers": PEER_PIN,
        "projection": PROJECTION_PIN,
        "dac": DAC_SHA,
        "zip": ZIP_SHA,
        "sha": h.hashfile(path),
        "summary": summary,
        "columns": ["distinct clinicians", "plan-counties", "plan-county-codes"],
        "limits": "ZIP county is a proxy only. No office capability, billing identity, participation or service credit.",
    }
    review = out / "review.json"
    review.write_text(json.dumps(report, indent=2))
    print(out, h.hashfile(review), summary["compatible"], summary["accepting"])
    print(
        q("""select panel,county,count(distinct npi),count(distinct npi) filter(exact_site),count(distinct npi) filter(unique_match),
       count(distinct(plan_id,county,code)) filter(unique_match),count(distinct(plan_id,county,code)) filter(unique_match and unique_zcta)
       from comparisons where unopposed and offcounty and compatible group by all order by all""").fetchall()
    )


def run():
    with h.reservation(35_000_000) as root, duckdb.connect(config=CONFIG) as db:
        out = Path(
            tempfile.mkdtemp(prefix="bridge-sites-", dir=h.data_directory(h.OUT))
        )
        audit(db, root, out)


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    parser = argparse.ArgumentParser()
    parser.add_argument("--scan", action="store_true")
    if parser.parse_args().scan:
        scan()
    else:
        run()


if __name__ == "__main__":
    main()
