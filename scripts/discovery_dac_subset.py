"""Extract only nominated state, ZIP and NPI triples from the private DAC cache."""

import argparse
import csv
import hashlib
import io
import json
from collections import defaultdict
from pathlib import Path

from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT

DAC = ROOT / "raw/parity20/mj5m-pzi6.csv"
HASH = "5069ba74f0926e08f838a363a8503db9e9c3ad6466d70484ea01285364914015"
URL = "https://data.cms.gov/provider-data/sites/default/files/resources/52c3f098d7e56028a298fd297cb0b38d_1796422519/DAC_NationalDownloadableFile.csv"
STREET = "e29323f637df5ee48ad56ae86285d0d32b4a227a4574104b53f24fa28372dfde"
OSCAR = {
    "OH": "b3fb1462aa1d7d87044973c243cb7ed22b428f014e5ce15f68a1124ad3c7b78b",
    "TN": "355dd525c210a7202f1f6b3dc325a498f1de01e85e5e748cdddda1c3928b8704",
}
FIELDS = [
    "NPI",
    "State",
    "ZIP Code",
    "City/Town",
    "adr_ln_1",
    "adr_ln_2",
    "Facility Name",
    "pri_spec",
    "org_pac_id",
    "adrs_id",
    "ln_2_sprs",
]


def targets(folder, oscar):
    result = defaultdict(set)
    path = folder / "street.json"
    require(digest(path) == STREET, "Geocoding input changed")
    for row in json.loads(path.read_bytes())["clinicians"]:
        result[row["npi"], row["state"], row["postal"]].add("centene")
    if oscar:
        for st, pin in OSCAR.items():
            path = oscar / (st + "_targets.csv")
            require(digest(path) == pin, "New Oscar targets")
            with path.open() as f:
                for row in csv.DictReader(f):
                    require(row["state"] == st, "Unexpected Oscar state")
                    result[row["npi"], st, row["postal"]].add("oscar")
    return result


class Hashed(io.RawIOBase):
    def __init__(self, stream):
        self.f = stream
        self.sha = hashlib.sha256()

    def readable(self):
        return True

    def readinto(self, b):
        n = self.f.readinto(b)
        if n:
            self.sha.update(memoryview(b)[:n])
        return n


def collect(stream, wanted):
    result = defaultdict(list)
    npis = {n for n, _, _ in wanted}
    rows = csv.reader(stream)
    names = next(rows)
    positions = [names.index(k) for k in FIELDS]
    require(names[0] == "NPI", "Wrong provider column")
    for line, v in enumerate(rows, 2):
        if not v or v[0] not in npis:
            continue
        npi, st, postal, city, street, suite, org, specialty, pac, address, suppress = (
            v[j] for j in positions
        )
        for name in sorted(wanted.get((npi, st, postal[:5]), ())):
            result[name].append(
                {
                    "row": line,
                    "npi": npi,
                    "state": st,
                    "postal": postal[:5],
                    "city": city,
                    "street": street,
                    "suite": suite,
                    "business": org,
                    "specialty": specialty,
                    "pac": pac,
                    "address_id": address,
                    "suppressed_suite": suppress,
                }
            )
    return result


def run(folder, oscar):
    wanted = targets(folder, oscar)
    with DAC.open("rb") as source:
        reader = Hashed(source)
        with io.TextIOWrapper(
            io.BufferedReader(reader, buffer_size=512000),
            encoding="utf-8-sig",
            newline="",
        ) as f:
            results = collect(f, wanted)
        require(reader.sha.hexdigest() == HASH, "DAC checksum changed")
    for name, rows in results.items():
        path = folder / (name + "_dac.json")
        with path.open("x") as f:
            json.dump(
                {
                    "sha256": HASH,
                    "source": URL,
                    "subset": name,
                    "checked": "2026-12-25",
                    "rows": rows,
                },
                f,
                sort_keys=True,
            )
        print(path, len(rows), len({r["npi"] for r in rows}), digest(path))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--oscar", type=Path)
    args = cli.parse_args()
    run(args.folder, args.oscar)
