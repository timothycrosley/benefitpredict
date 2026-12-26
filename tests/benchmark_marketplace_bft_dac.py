"""Private BFT clinician/practice cross-check. No admissions."""

import csv
import hashlib
import io
import json
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_ky_secondary import ZIP_SHA
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation
from tests.benchmark_marketplace_bft_parity import bc

SOURCE = ROOT / "reports/national-coordination/integration/bft-sites-_xfm1utw"
TARGET_PIN = "1c063d65d00fd01c159b1f7d082960b4e552840dbe14aa100c5e26a5592dc860"


def collect(targets, other, out):
    wanted = targets | other
    raw = []
    with bc.DAC.open("rb") as f:
        stream = bc.Hashed(f)
        with io.TextIOWrapper(
            io.BufferedReader(stream, 512000), encoding="utf-8-sig", newline=""
        ) as text:
            reader = csv.reader(text)
            header = next(reader)
            require(header[0] == "NPI", "DAC schema")
            positions = [0, *range(11, 27), 30]
            for row in reader:
                if row and row[0] in wanted:
                    raw.append([row[i] for i in positions])
        require(stream.sha.hexdigest() == bc.DAC_SHA, "Practice drift")
    for file, group in [("shared", other), ("bft", targets)]:
        path = out / (file + ".csv")
        with path.open("x", newline="") as sink:
            writer = csv.writer(sink)
            writer.writerow([header[i] for i in positions])
            writer.writerows(r for r in raw if r[0] in group)
        print(path, hashfile(path), flush=True)


def project(d, file, mapping):
    practices = defaultdict(set)
    with file.open(newline="") as stream:
        reader = csv.DictReader(stream)
        for r in reader:
            org = bc.name(r["Facility Name"])
            if org:
                practices[r["NPI"], org].add(
                    (
                        r["org_pac_id"],
                        r["State"],
                        r["ZIP Code"][:5],
                        bc.street(r["City/Town"]),
                        bc.street(r["adr_ln_1"] + " " + r["adr_ln_2"]),
                        r["adrs_id"],
                        r["ln_2_sprs"].strip(),
                    )
                )
    marks = []
    for n, provider, city, z, address, county in d.execute(
        "select distinct npi,provider,city,postal,address,county from t"
    ).fetchall():
        records = practices[n, bc.name(provider)]
        addresses = [
            r
            for r in records
            if r[0]
            and r[5]
            and r[6] in ("", "N")
            and r[1] == "TX"
            and r[4][:1].isdigit()
            and len(r[2]) == 5
            and r[2].isdigit()
        ]
        place = [r for r in addresses if r[2:4] == (z, city)]
        exact = [r for r in place if r[4] == address]
        marks.append(
            (
                n,
                provider,
                city,
                z,
                address,
                county,
                len(records),
                len(addresses),
                len(place),
                len(exact),
                mapping[z] == {county},
                county in mapping[z],
            )
        )
    d.execute(
        "create temp table matches as select unnest(?) npi,unnest(?) provider,unnest(?) city,unnest(?) postal,unnest(?) address,unnest(?) county,unnest(?) sites,unnest(?) usable,unnest(?) city_zip,unnest(?) exact_address,unnest(?) unique_county,unnest(?) possible_county",
        list(zip(*marks, strict=True)),
    )
    d.execute(
        "create temp table review as select * from t join matches using(npi,provider,city,postal,address,county)"
    )
    require(
        d.execute(
            "select (select count(*) from t)=(select count(*) from review)"
        ).fetchone()[0],
        "Projection drift",
    )


def main(other):
    require(
        len(other) == 8 and all(len(n) == 10 and n.isdigit() for n in other),
        "Shared targets",
    )
    with (
        reservation(4_000_000) as root,
        duckdb.connect(
            config={"threads": 1, "memory_limit": "70MB", "temp_directory": ""}
        ) as d,
    ):
        targets = SOURCE / "targets.parquet"
        require(hashfile(targets) == TARGET_PIN, "Target drift")
        d.read_parquet(str(targets)).create_view("t")
        people = {n for (n,) in d.execute("select distinct npi from t").fetchall()}
        require(len(people) == 118, "People drift")
        c = bc.META / "BFT-catalog.parquet"
        info = bc.META / "BFT-evidence.json"
        require(
            hashfile(info) == bc.PANELS_SHA["BFT"]
            and hashfile(c) == json.loads(info.read_bytes())["files"][c.name],
            "Catalog drift",
        )
        d.read_parquet(str(c)).create_view("catalog")
        raw = (root / "raw/parity20/zipcounty").read_bytes()
        require(hashlib.sha256(raw).hexdigest() == ZIP_SHA, "Postal drift")
        mapping = defaultdict(set)
        for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter="|"):
            mapping[row["GEOID_ZCTA5_20"]].add(row["GEOID_COUNTY_20"])
        out = Path(
            tempfile.mkdtemp(
                prefix="bft-dac-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        collect(people, other, out)
        project(d, out / "bft.csv", mapping)
        stats = {}
        for name, f in [
            ("all", "true"),
            ("same_practice", "sites>0"),
            ("unsuppressed", "usable>0"),
            ("city_zip", "city_zip>0"),
            ("street", "exact_address>0"),
            ("one_each", "exact_address=1 and sites=1 and site_count=1"),
            (
                "one_each_county",
                "exact_address=1 and sites=1 and site_count=1 and unique_county",
            ),
            (
                "one_each_county_city",
                "exact_address=1 and sites=1 and site_count=1 and unique_county and same_city",
            ),
            (
                "one_each_county_zip",
                "exact_address=1 and sites=1 and site_count=1 and unique_county and same_zip",
            ),
            (
                "one_each_split",
                "exact_address=1 and sites=1 and site_count=1 and possible_county and not unique_county",
            ),
        ]:
            stats[name] = (
                d.execute(f"""select code,count(distinct npi),count(distinct (county,provider_id)),count(distinct(plan_id,county,provider_id))
                 from review join catalog using(county) where {f} group by grouping sets ((),(code)) order by code""").fetchall()
            )
        file = out / "review.parquet"
        d.execute(
            "copy (from review order by all) to ? (format parquet,compression zstd)",
            [str(file)],
        )
        report = {
            "code_npis_practices_plan_practice_links": stats,
            "private": True,
            "credit": 0,
            "scope": "2026 historical. Clinician, billing identity and normalized practice names checked in parent. Exact, unsuppressed addresses, with alternative ZIP and city conflicts unresolved. ZIP geography is a proxy. No participation or capability inference.",
            "source": TARGET_PIN,
            "dac": bc.DAC_SHA,
            "zips": ZIP_SHA,
            "review": hashfile(file),
            "script": hashfile(Path(__file__)),
            "shared": hashfile(out / "shared.csv"),
            "bft": hashfile(out / "bft.csv"),
        }
        path = out / "report.json"
        path.write_text(json.dumps(report, indent=2))
        print(path, hashfile(path), stats)


if __name__ == "__main__":
    main(set(sys.argv[1:]))
