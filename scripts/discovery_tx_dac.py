"""Single-pass TX physician address lookup against approved frozen triples only."""

import csv
import io
import json
import os
from pathlib import Path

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

BASE = REPORT / "tx29418-target-adcckvdy"
TARGETS = "35e14a5bf7a989fd102a80468f901cfbcae1918bb611a432920a0de5f4a3345c"


def run():
    p = BASE / "targets.csv"
    require(digest(p) == TARGETS, "Updated targets")
    with p.open() as f:
        keys = {(r["npi"], r["state"], r["postal"]): ["TX"] for r in csv.DictReader(f)}
    require(
        len(keys) == 503
        and all(
            s == "TX" and n.isdigit() and len(n) == 10 and len(z) == 5
            for n, s, z in keys
        ),
        "Triples",
    )
    with DAC.open("rb") as src:
        raw = Hashed(src)
        with io.TextIOWrapper(
            io.BufferedReader(raw, buffer_size=512000), encoding="utf-8-sig", newline=""
        ) as f:
            rows = collect(f, keys)["TX"]
        require(raw.sha.hexdigest() == HASH, "CMS drift")
    return {
        "source": URL,
        "sha256": HASH,
        "targets": TARGETS,
        "checked": "2026-12-25",
        "rows": rows,
        "scope": "Exact NPI, state and ZIP only. No county, suite or price claim.",
    }


if __name__ == "__main__":
    os.umask(0o077)
    result = run()
    p = Path("build/discovery-census/tx_dac.json")
    with p.open("x") as f:
        json.dump(result, f, sort_keys=True)
    print(digest(p), len(result["rows"]), len({r["npi"] for r in result["rows"]}))
