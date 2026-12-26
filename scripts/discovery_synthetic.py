"""Extract preliminary plan and rate controls for local exchange identifiers only."""

import argparse
import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile

from scripts.discovery_rates import (
    KEYS,
    SHA,
    URL,
    complete,
    digest,
    require,
    scan,
    select_plans,
)

STATES = frozenset({"ID", "RI", "VT", "DC"})
FILED = "8d58d347019b129de892cbd360e643a6ca5ca40cf37c567d3b15afd53d6bd6a3"


def wanted(pid):
    return (
        pid[5:7] in {"RI", "VT", "DC"}
        or pid == "61589ID2360188"
        or pid[:7] in {"44648ID", "80588ID", "91278ID"}
    )


def run(archive, filings, out):
    require(digest(archive) == SHA and digest(filings) == FILED, "Changed inputs")
    rejected = []

    def record(header, line, fn, num):
        fields = line.decode("ascii").rstrip("\r\n").split("|")
        require(
            len(header) == len(fields) == 17 and fields[0][5:7] in ("RI", "VT"),
            "Unexpected rejected row",
        )
        rejected.append(
            {**dict(zip(header, fields, strict=True)), "shard": fn, "source_line": num}
        )

    with (
        ZipFile(archive) as z,
        z.open("2026-10-20-RBIS.zip") as sub,
        ZipFile(sub) as rb,
    ):
        eligible, holds = select_plans(rb, filings, states=STATES, controls=frozenset())
        plans = {p: v for p, v in eligible.items() if wanted(p)}
        require(len([p for p in plans if p[5:7] == "ID"]) == 20, "Idaho scope drift")
        data, bad, held, dupes, shards = scan(rb, plans, on_reject=record)
    out.mkdir(exist_ok=False, parents=True)
    require(len(rejected) == 384, "Quarantine shape changed")
    (out / "family.json").write_text(json.dumps(rejected, indent=2))
    with (out / "rates.csv").open("x", newline="") as stream:
        w = csv.writer(stream)
        w.writerow(KEYS)
        w.writerows(complete(data, bad, held))
    report = {
        "checked": datetime.now(UTC).isoformat(),
        "source": URL,
        "sha256": SHA,
        "filings_sha256": FILED,
        "states": sorted(STATES),
        "preliminary": plans,
        "holds": holds,
        "quarantine": [(p, msg, n) for (p, msg), n in sorted(held.items())],
        "duplicates": dupes,
        "shards": shards,
        "rates_sha256": digest(out / "rates.csv"),
        "scope": "Only 2027 published Plan Finder records. No approved rate, identity or enrollment claim. State sources and current filings take precedence.",
    }
    (out / "manifest.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n"
    )
    print(len(plans), len(data), len(bad), str(held)[:300], report["rates_sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("archive", "filings", "out"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    run(args.archive, args.filings, args.out)
