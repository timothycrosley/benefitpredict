"""Private HCPCS cash lines from the reviewed Houston hospital disclosure."""

import csv
import json
import re
import tempfile
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from scripts.marketplace_uhc_memorial import INDEX, URL
from scripts.marketplace_uhc_memorial_verify import DIGEST, NPI
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def charges(rows):
    grouped = defaultdict(set)
    for r in rows:
        require(len(r) == 27, "Wrong hospital schema")
        if (
            r[2] != "CDM"
            or r[4] != "RC"
            or r[6:9] != ["HCPCS", "facility", "both"]
            or not re.fullmatch("[0-9]{5}", r[5])
        ):
            continue
        key = (r[5], r[11], r[3], r[1])
        if not (
            r[1].isalnum()
            and r[3].isdigit()
            and re.fullmatch("([A-Z0-9]{2})?", r[11])
            and not any(r[9:11] + r[14:])
            and all(re.fullmatch("[0-9]+([.][0-9]{1,2})?", v) for v in r[12:14])
        ):
            grouped[key].add(None)
            continue
        gross, cash = (int(Decimal(v) * 100) for v in r[12:14])
        grouped[key].add(cash if 0 < cash <= gross else None)
    return sorted(
        (*k, next(iter(v))) for k, v in grouped.items() if len(v) == 1 and None not in v
    )


def repeated_cash(rows):
    """Collapse payer repetitions only on unanimous setting, gross and cash."""
    grouped = defaultdict(set)
    for r in rows:
        require(len(r) == 24, "Unexpected payer schema")
        if (
            r[2] != "HCPCS"
            or not re.fullmatch("[0-9]{5}", r[1])
            or r[4] != "RC"
            or not r[3].isdigit()
        ):
            continue
        key = (r[1], "", r[3], "")
        if (
            any(r[5:8])
            or r[8] not in {"both", "inpatient", "outpatient"}
            or not all(re.fullmatch("[0-9]+([.][0-9]{1,2})?", v) for v in r[9:11])
        ):
            grouped[key].add(None)
            continue
        gross, cash = (int(Decimal(v) * 100) for v in r[9:11])
        grouped[key].add((cash, r[8], gross) if 0 < cash <= gross else None)
    return sorted(
        (*key, *next(iter(v))[:2])
        for key, v in grouped.items()
        if len(v) == 1 and None not in v
    )


def louisiana(root):
    home = root / "raw/national-coverage/sthelena-df9xkhgw"
    source = home / "charges.csv"
    digest = "3850d6e6158e3d10c869e7278db56d2f628154ed8c9e42c1f01807d4abb274ac"
    require(
        hashfile(source) == digest
        and hashfile(home / "cms-hpt.txt")
        == "8bd6b5cb894bda0d670ee37aaa67db715498da7e7ddd79c8b6b8d82f0ea8ae05",
        "Hospital source drift",
    )
    with source.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        next(reader)
        meta = next(reader)
        fields = next(reader)
        require(
            meta[1] == "6/18/2026"
            and meta[5] == "1588614036"
            and fields[8:11]
            == ["setting", "standard_charge|gross", "standard_charge|discounted_cash"],
            "Hospital header drift",
        )
        rows = repeated_cash(reader)
    return write_cash(
        root,
        rows,
        meta[5],
        "2026-06-18",
        meta[4],
        digest,
        "https://www.sthph.com/cms-hpt.txt",
        "unspecified",
    )


def build():
    with reservation(10000000) as root:
        src = (
            data_directory(root / "raw/national-coverage/memorial-city" / INDEX)
            / "source.csv"
        )
        require(hashfile(src) == DIGEST, "Source drift")
        with src.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            next(reader)
            meta = next(reader)
            fields = next(reader)
            require(
                meta[5] == NPI
                and meta[1] == "2026-04-01"
                and fields[13] == "standard_charge|discounted_cash",
                "Header drift",
            )
            rows = charges(reader)
        write_cash(root, rows, NPI, meta[1], meta[4], DIGEST, URL, "facility")


def write_cash(root, rows, npi, date, address, digest, url, role):
    require(rows, "Empty cash schedule")
    out = Path(
        tempfile.mkdtemp(
            prefix="hospital-cash-",
            dir=data_directory(root / "staging/national-coverage"),
        )
    )
    path = out / "charges.csv"
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "hcpcs",
                "modifier",
                "revenue_code",
                "cdm",
                "discounted_cash_cents",
                "npi",
                "date",
                "billing_class",
                "setting",
                "source_sha",
            ]
        )
        writer.writerows(
            (*row[:5], npi, date, role, row[5] if len(row) > 5 else "both", digest)
            for row in rows
        )
    page = out / "index.html"
    page.write_text(
        Path(__file__)
        .with_suffix(".html")
        .read_text()
        .replace("CASH_ROWS", json.dumps(rows))
    )
    if role == "unspecified":
        text = page.read_text()
        start = text.index("Memorial Hermann")
        end = text.index("<label>", start)
        text = (
            text[:start]
            + """St. Helena Parish Hospital<br>16874 Hwy 43, Greensburg, LA 70441 · June 18, 2026
<p>Discounted cash line items from the hospital disclosure. Billing class and unit count are unspecified. Confirm setting, revenue code and other charges with the hospital. Insured costs and total visit amounts may differ.</p>
"""
            + text[end:]
        )
        page.write_text(
            text.replace("· Houston", "· Greensburg")
            .replace("cdm,cents]", "cdm,cents,setting]")
            .replace("' · Local '+cdm", "' · Setting '+setting")
        )
    proof = {
        "private": True,
        "source": url,
        "sha256": digest,
        "npi": npi,
        "date": date,
        "address": address,
        "rows": len(rows),
        "codes": len({r[0] for r in rows}),
        "csv": hashfile(path),
        "web": hashfile(page),
    }
    (out / "manifest.json").write_text(json.dumps(proof, indent=2))
    print(out, proof)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--louisiana", action="store_true")
    if parser.parse_args().louisiana:
        with reservation(10000000) as root:
            louisiana(root)
    else:
        build()
