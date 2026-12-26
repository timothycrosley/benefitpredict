"""Inspect public UnitedHealthcare exchange terms without projecting rates to plans."""

import gzip
import json
import re
import sqlite3
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import ijson

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

HOST = "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/"
SUFFIX = re.compile(r"_([A-Z]{2})NETWORKEXGN_in-network-rates\.json\.gz$")


def count_settings(stream):
    counts = Counter()
    for row in ijson.items(
        stream,
        "in_network.item.negotiated_rates.item.negotiated_prices.item",
        use_float=True,
    ):
        counts[
            (
                row.get("billing_class", "unknown"),
                row.get("setting", "unknown"),
                row.get("negotiated_type", "unknown"),
            )
        ] += 1
    require(bool(counts), "No prices")
    return [
        {"billing_class": k[0], "setting": k[1], "basis": k[2], "rows": count}
        for k, count in sorted(counts.items())
    ]


def scan(inventory):
    with sqlite3.connect(inventory.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("pragma temp_store=memory")
        records = db.execute(
            """select url,sha,bytes,path from source join asset using(sha)
            where url like ? order by bytes,url""",
            [HOST + "%NETWORKEXGN_in-network-rates.json.gz"],
        ).fetchall()
        plans = {
            url: sorted(
                {
                    row[0]
                    for row in db.execute(
                        "select distinct plan from routes where url=?", (url,)
                    )
                }
            )
            for url, _, _, _ in records
        }
    for url, sha, size, location in records:
        started = time.monotonic()
        match = SUFFIX.search(url)
        require(match and re.fullmatch("[0-9a-f]{64}", sha), "Unexpected UHC source")
        path = Path(location)
        require(
            path
            in {
                ROOT / base / sha[:2] / (sha + ".gz")
                for base in ("archive/blobs", "raw/marketplace-dec19/blobs")
            },
            "Unexpected path",
        )
        require(path.stat().st_size == size and hashfile(path) == sha, "Input drift")
        with gzip.open(path, "rb") as f:
            counts = count_settings(f)
        review = sum(r["rows"] for r in counts if r["setting"] != "inpatient")
        elapsed = round(time.monotonic() - started, 3)
        print(match[1], sha[:8], review, elapsed, flush=True)
        yield {
            "url": url,
            "sha256": sha,
            "bytes": size,
            "routed_candidates": plans[url],
            "terms": counts,
            "review": review,
            "elapsed_seconds": elapsed,
        }


def run(inventory):
    records = list(scan(inventory))
    require(records, "Missing disclosures")
    with reservation(10_000_000):
        out = Path(
            tempfile.mkdtemp(
                prefix="uhc-settings-",
                dir=data_directory(ROOT / "reports/national-discovery"),
            )
        )
        (out / "settings.json").write_text(json.dumps(records, indent=2))
        print(out, flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
