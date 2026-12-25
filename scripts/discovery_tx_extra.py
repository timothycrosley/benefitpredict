"""Cross-label and cross-biller vetoes before expanding TX geography."""

import json
import os
from collections import Counter

import duckdb

from scripts import discovery_tx_conflicts as check
from scripts import discovery_tx_ranges as tx

EXTRA = {"77327", "76049", "78013", "79226"}


def screen(db):
    return set(
        db.execute("""
        select npi,code from flags
        union
        select t.npi,t.code from t join h using(npi)
        join rr on rr.provider_group_id=h.provider_group_id and rr.billing_code=t.code
        where h.bill is distinct from t.bill or t.provider_group_id<>rr.provider_group_id
        or t.rate_group_id<>rr.rate_group_id or t.negotiated_rate is distinct from rr.negotiated_rate
    """).fetchall()
    )


def run(db):
    check.run(db)
    blocked = screen(db)
    peers = db.execute("""select distinct npi, code, provider_group_id, rate_group_id, other, alt
       from flags where not tx and same_npi order by all""").fetchall()
    tx.require(len(blocked) == 1056 and len(peers) == 2, "Peer review changed")
    g = tx.run(EXTRA, blocked)
    pilot = json.loads((tx.FOLDER / "tx-ranges.json").read_bytes())
    g.update(
        {
            "blocked": len(blocked),
            "priority_previous": [
                i
                for i, x in enumerate(pilot["rows"])
                if (x["lead"]["npi"], x["lead"]["code"]) not in blocked
            ],
            "previous_digest": check.RANGES,
            "peer_same_npi_bill_outside_tx_label": peers,
            "peer_columns": [
                "npi",
                "code",
                "group",
                "rate_group",
                "other_group",
                "other_rate_group",
            ],
            "veto": "Exclude other typed professional CPT schedules with 11 or unspecified POS and no modifier anywhere under same biller or NPI. Prior indices are zero-based and precede separate clinic and setting exclusions.",
        }
    )
    return g


if __name__ == "__main__":
    os.umask(0o077)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "210MB", "temp_directory": ""}
    ) as db:
        report = run(db)
    out = tx.FOLDER / "tx-extra.json"
    with out.open("x") as f:
        json.dump(report, f, sort_keys=True, indent=2)
    print(
        tx.digest(out),
        Counter((x["lead"]["target"], x["lead"]["code"]) for x in report["rows"]),
    )
