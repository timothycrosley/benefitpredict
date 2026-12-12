"""Optional search leads from existing medical price files, never coverage determinations."""

import csv
import json
import re
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import duckdb

# Individual clinicians with a principal taxonomy of family medicine, general internal
# medicine, general practice or general pediatrics. Exclude labs, suppliers and groups.
PRIMARY = {"207Q00000X", "207R00000X", "208D00000X", "208000000X"}
CARRIERS = ("bridgespan", "molina", "uhc", "wellpoint")


def addresses(source, wanted):
    # The CMS file is over 10GB. Reject irrelevant NPIs before decoding the full row.
    header = next(csv.reader([source.readline().decode("utf-8-sig")]))
    if header[0] != "NPI":
        raise ValueError("Unexpected NPPES format")
    city = header.index("Provider Business Practice Location Address City Name")
    state = header.index("Provider Business Practice Location Address State Name")
    tax = header.index("Healthcare Provider Taxonomy Code_1")
    dead = header.index("NPI Deactivation Date")
    for line in source:
        key = line.split(b",", 1)[0].strip(b'"')
        if key not in wanted:
            continue
        row = next(csv.reader([line.decode("utf-8")]))
        if row[dead] or row[tax] not in PRIMARY or row[state] not in {"WA", "OR", "ID"}:
            continue
        name = " ".join(row[city].split()).title()
        if name:
            yield key, (row[state], name)


def collect(parquet, archive):
    sources = defaultdict(set)
    with duckdb.connect() as con:
        for carrier in CARRIERS:
            path = parquet / f"kc_{carrier}" / "providers.parquet"
            for npi, in con.execute("SELECT DISTINCT npi FROM read_parquet(?) WHERE npi IS NOT NULL", [str(path)]).fetchall():
                sources[npi.encode()].add(carrier)
    counts = defaultdict(set)
    with zipfile.ZipFile(archive) as zf:
        name, = [s for s in zf.namelist() if re.fullmatch(r"npidata_pfile_\d+-(\d+)\.csv", s)]
        with zf.open(name) as stream:
            for npi, address in addresses(stream, sources):
                for carrier in sources[npi]:
                    counts[carrier, *address].add(npi)
    # Isolated addresses are especially susceptible to outdated registry data.
    cities = defaultdict(lambda: defaultdict(list))
    for (carrier, state, city), clinicians in sorted(counts.items()):
        if len(clinicians) >= 3:
            cities[carrier][state].append(city)
    if any("Seattle" not in cities[c]["WA"] for c in CARRIERS):
        raise ValueError("Review missing local provider references")
    return {"registry": name.split("-")[-1][:8], "cities": cities,
            "built": datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()}


def refresh(site: Path):
    from benefitpredict.warehouse import get_parquet_dir, get_raw_dir

    archive = max((get_raw_dir() / "nppes").glob("*.zip"), key=lambda p: p.stat().st_mtime, default=None)
    if not archive:
        raise ValueError("Run build-site with current provider and medical rate files first")
    result = collect(get_parquet_dir(), archive)
    target = site / "data/area-leads.json"
    with TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / target.name
        staged.write_text(json.dumps(result, separators=(",", ":")) + "\n")
        staged.replace(target)
