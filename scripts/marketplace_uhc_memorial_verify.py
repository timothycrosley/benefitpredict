"""Isolate hospital-published facility fee schedules. No plan or network joins."""

import csv
import json
import re
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_uhc_memorial import INDEX, URL
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

DIGEST = "dad95c2203954d570589e0fd368fdce0e0350331420b2591bf90a978d73b19de"
NPI = "1740233782"
REGISTRY = "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a"


def amount(row, basket):
    if not (
        row[1] in basket
        and row[2] == "HCPCS"
        and not any(row[3:7])
        and row[7:9] == ["facility", "outpatient"]
        and not any(row[9:12])
        and row[23] == "fee schedule"
        and row[26] == "APC"
        and not any(row[17:19])
        and re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", row[16])
    ):
        return None
    cents = int(Decimal(row[16]) * 100)
    return cents if cents > 0 else None


def run():
    folder = ROOT / "raw/national-coverage/memorial-city" / INDEX
    path = folder / "source.csv"
    log = json.loads((folder / "attempts.json").read_bytes())
    require(
        hashfile(path) == DIGEST == log[-1]["prefix_sha256"]
        and log[-1]["url"] == URL
        and log[-1]["status"] == 200,
        "Wrong disclosure",
    )
    registry = REG / "registry.parquet"
    require(hashfile(registry) == REGISTRY, "Registry drift")
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        require(
            d.execute(
                """select county from read_parquet(?) where npi=? and kind='2' and organization='MEMORIAL HERMANN HEALTH SYSTEM'
           and state='TX' and city='HOUSTON' and postal='77024' and regexp_matches(tax,'(^| )282N00000X( |$)')""",
                [str(registry), NPI],
            ).fetchall()
            == [("48201",)],
            "Unverified registration",
        )
    counts = Counter()
    schedules = defaultdict(set)
    basket = set(codes())
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        next(reader)
        values = next(reader)
        require(
            values[:8]
            == [
                "Memorial Hermann Memorial City Medical Center",
                "2026-04-01",
                "3.0.0",
                "Memorial Hermann Memorial City Medical Center",
                "921 Gessner, Houston, TX 77024",
                NPI,
                "000302",
                "true",
            ],
            "Hospital drift",
        )
        fields = next(reader)
        for row in reader:
            require(len(row) == len(fields) == 27, "Schema drift")
            payer, plan = row[14:16]
            if "exchange" not in plan.lower():
                continue
            counts[
                payer.lower(),
                plan.lower(),
                row[7],
                row[8],
                row[2],
                row[23],
                bool(row[16]),
                bool(row[18]),
            ] += 1
            cents = amount(row, basket)
            if cents:
                schedules[payer, plan, row[1]].add(cents)
    unique = [(*k, next(iter(v))) for k, v in sorted(schedules.items()) if len(v) == 1]
    proof = {
        "url": URL,
        "attempts": log,
        "source_sha256": DIGEST,
        "registry": REGISTRY,
        "hospital": values[0],
        "date": values[1],
        "address": values[4],
        "npi": NPI,
        "license_tx": values[6],
        "schema": values[2],
        "scope": "hospital-published APC fee schedule only, no plan, network, CCN, professional component or site-level claim",
        "code_type": "HCPCS",
        "basis": "fee schedule",
        "setting": "outpatient",
        "billing_class": "facility",
        "modifier": "",
        "notes": "APC",
        "ambiguous": len(schedules) - len(unique),
        "rows": len(unique),
        "breakdown": [
            dict(
                zip(
                    [
                        "payer",
                        "plan",
                        "class",
                        "setting",
                        "code_type",
                        "methodology",
                        "dollars",
                        "algorithm",
                        "rows",
                    ],
                    (*k, v),
                    strict=True,
                )
            )
            for k, v in sorted(counts.items())
        ],
    }
    with reservation(10_000_000):
        out = Path(
            tempfile.mkdtemp(
                prefix="uhc-memorial-",
                dir=data_directory(ROOT / "reports/national-discovery"),
            )
        )
        target = out / "research-only.csv"
        with target.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["payer", "payer_plan_label", "code", "cents"])
            writer.writerows(unique)
        proof["research_sha256"] = hashfile(target)
        (out / "evidence.json").write_text(json.dumps(proof, indent=2))
        print(out, len(unique), len(schedules) - len(unique))


if __name__ == "__main__":
    run()
