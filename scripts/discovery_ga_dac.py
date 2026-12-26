"""One serial Medicare practice projection for three private geographic reviews."""

import csv
import gzip
import io
import json
import os
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.discovery_dac_subset import (
    DAC,
    HASH,
    URL,
    Hashed,
    collect,
    digest,
    require,
)
from scripts.discovery_uhc import REPORT

PINS = {
    "oscar-GA063-kye98crc": "0da3c1cededd66ea1ebff057102bef05f14847d3183b660b21154d96716d4df2",
    "oscar-GA065-hckelmoe": "93a8e97b3675d4f00ad9a076dd2941ecb5b8ec668f87cf3993edbd854251dbdd",
}
TARGET = Path("build/discovery-centene-ga-ky/targets.csv")
OUT = Path("build/discovery-census/ga-ky.json.gz")


def nominate():
    wanted = defaultdict(set)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "125MB", "temp_directory": ""}
    ) as db:
        for name, pin in PINS.items():
            src = REPORT / name
            require(digest(src / "evidence.json") == pin, "Changed panel")
            m = json.loads((src / "evidence.json").read_bytes())
            for table in ("missing", "other_site"):
                p = src / (table + ".parquet")
                require(digest(p) == m["exports"][p.name], "Directory drift")
                for n, s, z in db.execute(
                    "select distinct npi,state,zip5 from read_parquet(?) where kind='1' and state='GA' and as_of='2026-12-19' and regexp_full_match(zip5,'[0-9]{5}') and accepting='accepting'",
                    [str(p)],
                ).fetchall():
                    wanted[n, s, z].add("oscar")
    require(
        digest(TARGET)
        == "1afa5e1c0dc603032fbc5cfa739ce5b4cc36dc44457e29bdcd8917e147af4086",
        "New Centene targets",
    )
    with TARGET.open() as f:
        for r in csv.DictReader(f):
            require(
                r["state"] in ("GA", "KY")
                and len(r["postal"]) == 5
                and len(r["npi"]) == 10,
                "Target",
            )
            wanted[r["npi"], r["state"], r["postal"]].add("centene")
    return wanted


def run():
    os.umask(0o077)
    wanted = nominate()
    print(len(wanted), flush=True)
    with DAC.open("rb") as source:
        reader = Hashed(source)
        with io.TextIOWrapper(
            io.BufferedReader(reader, buffer_size=512000),
            encoding="utf-8-sig",
            newline="",
        ) as f:
            rows = collect(f, wanted)
        require(reader.sha.hexdigest() == HASH, "Changed DAC")
    report = {
        "source": URL,
        "sha256": HASH,
        "inputs": PINS,
        "targets": digest(TARGET),
        "date": "2026-12-25",
        "rows": rows,
    }
    body = gzip.compress(
        json.dumps(report, sort_keys=True).encode(), compresslevel=4, mtime=0
    )
    require(len(body) < 8000000, "Use data volume for larger outputs")
    with OUT.open("xb") as f:
        f.write(body)
    print(digest(OUT), len(body), {k: len(v) for k, v in rows.items()})


if __name__ == "__main__":
    run()
