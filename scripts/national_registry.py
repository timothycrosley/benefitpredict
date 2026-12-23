"""Build a private active-provider index for state rate screening."""

import csv
import hashlib
import io
import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.national_batch import read
from scripts.wa_storage import ROOT, data_directory, reservation

REG = ROOT / "staging/national-providers-20261220"


def checked(name):
    (row,) = [r for r in read("parity20/manifest") if r["name"] == name]
    path = ROOT / "raw/parity20" / name
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != row["sha256"]:
            raise ValueError(name)
    return path


def counties():
    areas = {
        k: p.stem
        for p in Path("site/us/data").glob("??.json")
        for k in json.loads(p.read_bytes())
    }
    matches = defaultdict(set)
    with checked("zipcounty").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f, delimiter="|"):
            postal, fips = row["GEOID_ZCTA5_20"], row["GEOID_COUNTY_20"]
            state = "WA" if fips.startswith("53") else areas.get(fips)
            if postal and state:
                matches[state, postal].add(fips)
    return {k: next(iter(v)) for k, v in matches.items() if len(v) == 1}


def rows():
    county = counties()
    with ZipFile(checked("NPPES_Data_Dissemination_December_2026_V2.zip")) as z:
        (name,) = [
            n for n in z.namelist() if re.fullmatch(r"npidata_pfile_\d+-\d+.csv", n)
        ]
        with io.TextIOWrapper(z.open(name), encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream)
            header = next(reader)
            if (
                header[39] != "NPI Deactivation Date"
                or header[32]
                != "Provider Business Practice Location Address Postal Code"
            ):
                raise ValueError("Registry schema")
            tax = [
                i
                for i, k in enumerate(header)
                if k.startswith("Healthcare Provider Taxonomy Code_")
            ]
            if len(tax) != 15:
                raise ValueError("Registry taxonomy schema")
            for r in reader:
                if r[39] or not r[30] or not re.fullmatch("[12][0-9]{9}", r[0]):
                    continue
                state, postal = r[31], r[32][:5]
                if not re.fullmatch("[A-Z]{2}", state):
                    continue
                yield (
                    r[0],
                    r[1],
                    state,
                    county.get((state, postal)),
                    postal,
                    r[30],
                    " ".join(r[i] for i in tax if r[i]),
                    r[4] if r[1] == "2" else "",
                )


def main():
    with reservation(12_000_000_000, packaging=True):
        data_directory(REG)
        with tempfile.TemporaryDirectory(dir=REG) as tmp:
            tmp = Path(tmp)
            src = tmp / "registry.csv"
            with src.open("w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(
                    [
                        "npi",
                        "kind",
                        "state",
                        "county",
                        "postal",
                        "city",
                        "tax",
                        "organization",
                    ]
                )
                writer.writerows(rows())
            with duckdb.connect(
                config={"threads": 4, "temp_directory": str(tmp / "spill")}
            ) as db:
                out = tmp / "registry.parquet"
                db.execute(
                    """copy (select * from read_csv(?,header=true,all_varchar=true)
                     order by state,county,npi) to ? (format parquet, compression zstd)""",
                    [str(src), str(out)],
                )
                count, distinct, covered = db.execute(
                    "select count(*),count(distinct npi),count(distinct state) filter(county is not null) from read_parquet(?)",
                    [str(out)],
                ).fetchone()
                print(count, distinct, covered)
                if count != distinct or covered != 51:
                    raise ValueError("Registry coverage")
                out.replace(REG / "registry.parquet")


if __name__ == "__main__":
    main()
