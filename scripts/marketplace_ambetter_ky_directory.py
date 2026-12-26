"""Kentucky Ambetter all-plan compact clinician listings and retained preferred-tier evidence."""

import csv
import gzip
import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_bcbstx import MANIFEST
from scripts.national_ambetter_network import PRODUCTS, service_areas
from scripts.national_ambetter_network import ROOT as SITE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

INDEX = ROOT / "raw/parity20/mr49004FL-5e0c4d7e17f3df9c"
INDEX_HASH = "ddfb53fced1156f6fd2680bc2843e57b71fa249e751d9dce0908de7f3a8fefe9"
PREFIX = "https://api.centene.com/ambetter/reference/provider_individual_"


def compact():
    locations = set()
    hashes = {}
    for county, state in service_areas().items():
        if state != "KY":
            continue
        path = SITE / "standards/ambetter-network" / (county + ".json")
        hashes[county] = hashfile(path)
        obj = json.loads(path.read_bytes())
        for k, _name, i, npi, day, *_ in obj["rows"]:
            if obj["categories"][k][0] != "Clinician":
                continue
            street, city, postal, _phone = obj["sites"][i]
            locations.add(
                (npi, city.strip().upper(), postal, street, obj["dates"][day], county)
            )
    require(
        len(hashes) == 108 and len(PRODUCTS["KY"]) == 22, "Unexpected Ambetter roster"
    )
    return locations, hashes


def records(stream):
    # These pinned arrays indent each outer object by exactly one space.
    # Only deserialize rows with Kentucky addresses, but count every NPI.
    buf = b""
    sep = b"\n },\n {\n"
    first = stream.read(5)
    require(first == b"[\n {\n", "New directory layout")
    while chunk := stream.read(2**21):
        parts = (buf + chunk).split(sep)
        buf = parts.pop()
        for part in parts:
            require(part.count(b'"npi": ') == 1, "Invalid NPI count")
            if b'"state": "KY"' in part:
                yield json.loads(b"{" + part + b"}")
        require(len(buf) < 4_000_000, "Invalid row boundary")
    require(
        buf.rstrip().endswith(b"]") and buf.count(b'"npi": ') == 1, "Incomplete roster"
    )
    yield json.loads(b"{" + buf.rstrip()[:-1])


def verified(item, lookup):
    if (
        item["type"] != "INDIVIDUAL"
        or not "2025-12-25" <= item["last_updated_on"] <= "2026-12-25"
    ):
        return
    preferred = {
        p["plan_id"]
        for p in item["plans"]
        if p["plan_id_type"] == "HIOS-PLAN-ID"
        and p["network_tier"] == "PREFERRED"
        and 2027 in p["years"]
    }
    if not PRODUCTS["KY"] <= preferred:
        return
    for a in item.get("addresses") or []:
        if a["state"] != "KY":
            continue
        street = " ".join(
            (str(a.get("address") or "") + " " + str(a.get("address_2") or "")).split()
        )
        city = " ".join(str(a.get("city") or "").upper().split())
        key = (
            item["npi"],
            city,
            str(a.get("zip") or "")[:5],
            street,
            item["last_updated_on"],
        )
        if key in lookup:
            yield (*key, lookup[key], item.get("accepting"))


def run(manifest):
    require(
        hashfile(manifest) == MANIFEST and hashfile(INDEX) == INDEX_HASH,
        "Manifest drift",
    )
    urls = sorted(
        s
        for s in json.loads(INDEX.read_bytes())["provider_urls"]
        if s.startswith(PREFIX)
    )
    with manifest.open() as f:
        entries = {r["source"]: r for r in csv.DictReader(f) if r["source"] in urls}
    require(len(set(urls)) == len(entries) == 64, "Directory coverage")
    locations, hashes = compact()
    lookup = {r[:-1]: r[-1] for r in locations}
    require(len(lookup) == len(locations), "Conflicting county")
    records_out = set()
    sources = {}
    for i, url in enumerate(urls, 1):
        info = entries[url]
        path = Path(info["path"])
        require(
            path.name == url.split("/")[-1] + ".gz"
            and path.stat().st_size == int(info["bytes"]),
            "Cache mismatch",
        )
        sources[url] = hashfile(path)
        with gzip.open(path) as f:
            for row in records(f):
                records_out.update((*r, path.name) for r in verified(row, lookup))
        if i % 8 == 0:
            print(i, len(records_out), flush=True)
    print(
        len(locations), len(records_out), len({r[0] for r in records_out}), flush=True
    )
    with duckdb.connect(
        config={"threads": 1, "max_temp_directory_size": "0GB", "memory_limit": "600MB"}
    ) as d:
        d.execute(
            "create temp table directory(npi varchar,city varchar,postal varchar,street varchar,as_of date,county varchar,accepting varchar,shard varchar)"
        )
        d.executemany(
            "insert into directory values(?,?,?,?,?,?,?,?)", sorted(records_out)
        )
        with reservation(25_000_000):
            out = Path(
                tempfile.mkdtemp(
                    prefix="ambetter-ky-directory-",
                    dir=data_directory(ROOT / "reports/national-discovery"),
                )
            )
            dest = out / "directory.parquet"
            d.execute(
                "copy (from directory order by all) to ? (compression zstd)",
                [str(dest)],
            )
            (out / "evidence.json").write_text(
                json.dumps(
                    {
                        "compact": hashes,
                        "manifest": MANIFEST,
                        "index": INDEX_HASH,
                        "sources": sources,
                        "plans": sorted(PRODUCTS["KY"]),
                        "sha256": hashfile(dest),
                    },
                    indent=2,
                )
            )
            print(out)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
