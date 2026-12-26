"""Resolve ambiguous hospital ZIPs using CMS site addresses and Census counties."""

import csv
import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.national_address import street_keys
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CMS = ROOT / "raw/national-coverage/cms/d3bf87c5505155f549d603688414f3c6.csv"
NPPES = ROOT / "raw/parity20/NPPES_Data_Dissemination_December_2026_V2.zip"
CENSUS = ROOT / "raw/parity20/zipcounty"
INPUTS = {
    CMS: "ff2a82a7149975fb86348e7f901aa3bcd9f3701e8b0ecd0ab34702df193ff559",
    NPPES: "91968ae618cc08fef1eea70dbdb185d6d3ead65441d1ebc4c18feec334e9abae",
    CENSUS: "3ed41278d637dc249e0323306f68be8a6c234e3090f4de88ef328dee71aeaaaf",
}


def label(text):
    return re.sub("[^A-Z0-9]", "", text.upper())


def counties():
    codes = defaultdict(set)
    for path in Path("site/us/data").glob("??.json"):
        for fips, v in json.loads(path.read_bytes()).items():
            codes[
                path.stem,
                label(re.sub(" (County|Parish|Borough|Census Area)$", "", v[0])),
            ].add(fips)
    zips = defaultdict(set)
    with CENSUS.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="|"):
            zips[r["GEOID_ZCTA5_20"]].add(r["GEOID_COUNTY_20"])
    sites = defaultdict(set)
    with CMS.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            state, postal = r["State"], r["ZIP Code"]
            options = codes[state, label(r["County/Parish"])]
            if len(options) != 1 or not options <= zips[postal]:
                continue
            for street in street_keys(r["Address"]):
                sites[state, postal, label(r["City/Town"]), street].add(
                    (next(iter(options)), r["Facility ID"])
                )
    return sites


def resolve(sites, state, postal, city, street):
    hits = set()
    for key in street_keys(street):
        hits.update(sites.get((state, postal, label(city), key), ()))
    return next(iter(hits)) if len(hits) == 1 else None


def run():
    with (
        reservation(2000000000),
        duckdb.connect(config={"threads": 3, "max_temp_directory_size": "0GB"}) as d,
    ):
        for p, h in INPUTS.items():
            require(hashfile(p) == h, "Input drift " + p.name)
        out = Path(
            tempfile.mkdtemp(
                prefix="hospital-counties-",
                dir=data_directory(ROOT / "reports/national-discovery"),
            )
        )
        print(out, flush=True)
        sites = counties()
        reg = REG / "registry.parquet"
        rows = d.execute(
            """select npi,state,postal,city,county from read_parquet(?) where kind='2'
            and regexp_matches(tax,'(^| )(27[0-9]|28[0-9]|261QA1903X|261QE0700X)')""",
            [str(reg)],
        ).fetchall()
        wanted = {
            n.encode(): (st, zip, city, county) for n, st, zip, city, county in rows
        }
        print(len(sites), len(wanted), flush=True)
        with ZipFile(NPPES) as z, (out / "matches.csv").open("w", newline="") as output:
            (name,) = [
                p for p in z.namelist() if re.fullmatch(r"npidata_pfile_\d+-\d+.csv", p)
            ]
            w = csv.writer(output)
            w.writerow(
                [
                    "npi",
                    "state",
                    "postal",
                    "city",
                    "street",
                    "county",
                    "ccn",
                    "previous",
                ]
            )
            with z.open(name) as f:
                header = next(csv.reader([next(f).decode()]))
                require(
                    header[28]
                    == "Provider First Line Business Practice Location Address"
                    and header[39] == "NPI Deactivation Date",
                    "NPPES columns",
                )
                count = 0
                for line in f:
                    key = line.split(b",", 1)[0].strip(b'"')
                    if key not in wanted:
                        continue
                    row = next(csv.reader([line.decode()]))
                    count += 1
                    st, postal, city, prior = wanted.pop(key)
                    require(
                        row[1] == "2"
                        and not row[39]
                        and (row[31], row[32][:5], row[30]) == (st, postal, city),
                        "Registry drift",
                    )
                    hit = resolve(sites, st, postal, city, row[28])
                    if hit and prior in (None, hit[0]):
                        w.writerow([row[0], st, postal, city, row[28], *hit, prior])
                require(count == len(rows), "Missing registry rows")
        d.execute(
            """copy (from read_csv(?,all_varchar=true) order by state,county,npi) to ? (compression zstd)""",
            [str(out / "matches.csv"), str(out / "matches.parquet")],
        )
        counts = d.execute(
            """select count(*),countif(previous is null),count(distinct county) filter(previous is null),count(distinct state) filter(previous is null) from read_parquet(?)""",
            [str(out / "matches.parquet")],
        ).fetchall()[0]
        print(counts, flush=True)
        (out / "evidence.json").write_text(
            json.dumps(
                {
                    "inputs": {p.name: h for p, h in INPUTS.items()},
                    "registry": hashfile(reg),
                    "counts": counts,
                    "sha256": hashfile(out / "matches.parquet"),
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    run()
