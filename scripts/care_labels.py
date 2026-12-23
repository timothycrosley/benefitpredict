"""Add searchable WA-only ranges and a compact label index to a local care candidate."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import re
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.care_ranges import ROOT, aggregate, pack
from scripts.wa_scan import Scan

# October 2026 CMS ASP NDC-HCPCS crosswalk. Use only product identity and
# unit facts for Level II codes. Never export the short description column.
CMS = "https://www.cms.gov/files/zip/october-2026-ndc-hcpcs-crosswalk-final.zip"
SHA = "e6bbf7c61e6d8bbbe83cac1272772ef7e5ff2ff2dc7029a75eede77201ef5ab1"


def drug_facts(rows):
    products = defaultdict(set)
    for row in rows:
        if len(row) < 6 or not re.fullmatch(r"[A-CE-Z]\d{4}", row[0]):
            continue
        products[row[0]].add((" ".join(row[4].split()), row[5].strip()))
    facts = {}
    for code, pairs in products.items():
        if len(pairs) != 1:
            continue
        name, unit = next(iter(pairs))
        if name and re.fullmatch(r"\d+(?:\.\d+)? (MG|ML|GM|MCG|UNITS?|IU|MEQ)", unit):
            n, scale = unit.split()
            scale = {"ML": "mL", "GM": "g", "IU": "IU", "MEQ": "mEq"}.get(scale, scale.lower())
            facts[code] = [name, f"per {n} {scale}"]
    return facts


def build(wa, index, crosswalk, deny, out):
    if hashlib.sha256(crosswalk.read_bytes()).hexdigest() != SHA:
        raise ValueError("Expected the October 2026 CMS crosswalk")
    with ZipFile(crosswalk) as archive:
        (file,) = [p for p in archive.namelist() if " ASP " in p and p.endswith(".csv")]
        drugs = drug_facts(csv.reader(io.TextIOWrapper(archive.open(file), encoding="cp1252")))
    words = json.loads(deny.read_bytes())
    if not words:
        raise ValueError("Empty restricted wording dictionary")
    scanner = Scan(words)
    with gzip.open(index) as stream:
        catalog = json.load(stream)
    db = duckdb.connect(config={"memory_limit": "4GB", "threads": 4, "temp_directory": str(out.parent / "scratch")})
    db.read_parquet(str(wa / "prices.parquet")).create_view("prices")
    db.read_parquet(str(wa / "providers.parquet")).create_view("providers")
    db.execute("create table counties(county varchar, fips varchar)")
    db.executemany("insert into counties values (?,?)", [
        (name.removesuffix(" County"), fips) for path, name, _, fips in
        (line.split("|") for line in (ROOT / "site/zip-areas.txt").read_text().splitlines())
        if path.startswith("wa/")])
    db.execute("""create table evidence as select row_number() over () id, * from (
        select 'WA' as state, fips as county, code, network, unnest(cents) as price,
               provider as name, city from prices join providers using(county,provider_id)
               join counties using(county)
        where basis='negotiated' and not regexp_matches(code,'^D[0-9]{4}')
        ) where price>0""")
    # Keep original multi-state aggregates for codes also in the national catalog.
    national = json.loads((ROOT / "site/us/prices/index.json").read_text())["codes"]
    stats = {code: values for code, *values in aggregate(db, "code", "true") if code not in national}
    ids = {i for values in stats.values() for i in [values[-3], values[-2], *values[-1]]}
    db.execute("create table wanted as select unnest(?::BIGINT[]) as id", [list(ids)])
    cursor = db.execute("select * from evidence semi join wanted using(id)")
    fields = [col[0] for col in cursor.description][1:]
    witnesses = {i: dict(zip(fields, values)) for i, *values in cursor.fetchall()}
    groups, codes, shards = {}, {}, defaultdict(dict)
    for code, values in sorted(stats.items()):
        group = catalog["groups"][catalog["codes"][code]]["name"].split(" · ")[0]
        scanner.string(group)
        group_id = groups.setdefault(group, len(groups))
        bucket = hashlib.sha256(code.encode()).hexdigest()[:2].upper()
        codes[code] = [group_id, bucket]
        shards[bucket][code] = pack(values, witnesses)
    approved = {}
    for code in drugs.keys() & (codes.keys() | national.keys()):
        try:
            scanner.walk(drugs[code])
        except ValueError:
            continue
        approved[code] = drugs[code]
    for bucket, entries in shards.items():
        with (out / f"WA-{bucket}.json").open("x") as stream:
            json.dump(entries, stream, separators=(",", ":"))
    with (out / "LABELS.json").open("x") as stream:
        json.dump(dict(groups=list(groups), codes=codes, drugs=approved, source=CMS), stream, separators=(",", ":"))
    print(len(codes), "additional codes,", len(groups), "service groups,", len(approved), "CMS product mappings")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("wa", "index", "crosswalk", "deny", "out"):
        parser.add_argument(arg, type=Path)
    build(**vars(parser.parse_args()))
