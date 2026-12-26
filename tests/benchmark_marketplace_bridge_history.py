"""Produce anonymous historical office evidence without selecting a contract."""

import csv
import json
import tempfile
from decimal import Decimal
from pathlib import Path

from tests.benchmark_marketplace_bridge_raw import MATCHES, SHA, h

PEERS = h.OUT / "bridge-peers-lq4mz14z"
RAW = h.OUT / "bridge-raw-v3jaz9x7"


def main():
    panels = h.checked(
        PEERS / "review.json",
        "b57768b36147fa095e9cdd1c7e058c842e52aa751694c6f41684e50e1f07d8bf",
    )
    raw = h.checked(
        RAW / "review.json",
        "718cfa3111db0a8fe91100923b93c635c1f51a69b5a1b45a50c71140fc5c73b1",
    )
    h.require(h.hashfile(MATCHES) == SHA, "Registry drift")
    witnesses = {}
    paths = []
    for sha, receipt in raw.items():
        f = RAW / (sha + ".jsonl")
        h.require(h.hashfile(f) == receipt["proof"], "Raw drift")
        for k in receipt["panels"]:
            p = PEERS / (k + ".parquet")
            h.require(
                h.hashfile(p) == panels["panels"][k]["sha"]
                and panels["panels"][k]["source"] == sha,
                "Peer drift",
            )
            paths.append(str(p))
        for i, line in enumerate(f.read_text().splitlines(), 1):
            w = json.loads(line)
            if w["status"] == "active":
                key = tuple(w["scope"])
                entry = witnesses.setdefault(
                    key, {"sha": sha, "prices": set(), "anchors": set(), "lines": []}
                )
                amount = int(Decimal(str(w["terms"]["negotiated_rate"])) * 100)
                entry["prices"].add(amount)
                entry["anchors"].add((w["group"], amount))
                entry["lines"].append(i)

    output = set()
    with h.duckdb.connect(config={**h.CONFIG, "memory_limit": "200MB"}) as d:
        rows = d.execute(
            """select panel,plan_id,county,code,role,npi,org,provider_group_id,cents,singleton,amounts
    from read_parquet(?) x join read_parquet(?) p using(panel,plan_id,county,provider_id,org,provider_group_id,npi,role,code,cents)
    where aligned and compatible and accepting='accepting'""",
            [str(MATCHES), paths],
        ).fetchall()
        for k, plan, county, c, r, n, org, g, a, s, peer in rows:
            w = witnesses[k, c, n, org, "11"]
            prices = w["prices"]
            h.require((g, a) in w["anchors"] and prices <= set(peer), "Missing witness")
            label = (
                "multiple"
                if len(prices) > 1
                else "single after peer review"
                if s
                else "single with peer uncertainty"
            )
            output.add(
                (
                    k,
                    plan,
                    county,
                    c,
                    r,
                    "11",
                    label,
                    json.dumps(sorted(prices)),
                    w["sha"],
                    json.dumps(w["lines"]),
                    "historical only, no service site or current contract inferred",
                )
            )
    h.require(
        len(output) == len({x[1:4] for x in output}) == 199, "Review population drift"
    )
    with h.reservation(500000):
        out = Path(
            tempfile.mkdtemp(prefix="office-history-", dir=h.data_directory(h.OUT))
        )
        dest = out / "evidence.csv"
        with dest.open("x", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "panel",
                    "plan",
                    "county",
                    "code",
                    "role",
                    "pos",
                    "status",
                    "observed_cents",
                    "source_sha",
                    "witness_lines_one_based",
                    "limits",
                ]
            )
            writer.writerows(sorted(output))
        print(out, h.hashfile(dest))


if __name__ == "__main__":
    main()
