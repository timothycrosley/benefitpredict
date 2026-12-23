"""Add a compact nationwide label index to a local care candidate."""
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


def build(public, index, crosswalk, deny, out):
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
    names = {}
    for file in sorted(public.glob("*/index.json")):
        state = json.loads(file.read_bytes())
        for code, key in state["codes"].items():
            names.setdefault(code, state["groups"][key]["name"].split(" · ")[0])
    groups, codes = {}, {}
    for path in sorted(out.glob("*.json")):
        code = path.stem
        if code in ("all", "LABELS"):
            continue
        group = names.get(code, "Medical service")
        if code in catalog["codes"]:
            group = catalog["groups"][catalog["codes"][code]]["name"].split(" · ")[0]
        elif code.startswith("MS-DRG-"):
            group = "Hospital stay"
        scanner.string(group)
        codes[code] = groups.setdefault(group, len(groups))
    approved = {}
    for code in drugs.keys() & codes.keys():
        try:
            scanner.walk(drugs[code])
        except ValueError:
            continue
        approved[code] = drugs[code]
    with (out / "LABELS.json").open("x") as stream:
        json.dump(dict(groups=list(groups), codes=codes, drugs=approved, source=CMS), stream, separators=(",", ":"))
    print(len(codes), "codes,", len(groups), "service groups,", len(approved), "CMS product mappings")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("public", "index", "crosswalk", "deny", "out"):
        parser.add_argument(arg, type=Path)
    build(**vars(parser.parse_args()))
