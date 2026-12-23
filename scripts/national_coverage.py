"""Audit the December state release receipts and report price availability by year."""

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.national_release import CANDIDATES, DEST, VERSION, hashfile, read
from scripts.national_verify import require

CACHE = (
    CANDIDATES / "verification-cache/datasets--benefitpredict--rates-staging/snapshots"
)


def receipts(states):
    found = {}
    for log in Path("build").glob("ship-*-??.log"):
        body = log.read_text()
        done = re.search(
            r"^Verified R2 (\d+) (releases/marketplace-prices-2026\.12\.20\.([a-f0-9]{16})/([A-Z]{2})/)$",
            body,
            re.MULTILINE,
        )
        if not done:
            continue
        count, prefix, version, state = done.groups()
        hf = re.search(
            r"^Verified private staging ([0-9a-f]{40}) " + re.escape(prefix) + "$",
            body,
            re.MULTILINE,
        )
        require(
            hf and state in states and state not in found,
            "Missing or conflicting receipt " + state,
        )
        path = CANDIDATES / version / state
        index = path / "web/index.json"
        meta = json.loads(index.read_bytes())
        require(
            hashfile(index)[:16] == version
            and meta["catalog"] == VERSION
            and meta["state"] == state,
            "Index identity",
        )
        entries = {**meta["tables"], **meta["codes"]}
        require(len(entries) + 1 == int(count), "Object count")
        for name, (_, digest) in entries.items():
            require(
                hashfile(path / "web" / (name + ".json.gz")) == digest,
                "Web object " + name,
            )
        remote = CACHE / hf[1] / prefix
        snapshot = json.loads((remote / "snapshot.json").read_bytes())
        require(snapshot["website"] == prefix, "Snapshot mismatch")
        for key in ("plans.parquet", "providers.parquet", "prices.parquet"):
            require(
                hashfile(path / key)
                == snapshot["sha256"][key]
                == hashfile(remote / key),
                "Parquet mismatch " + key,
            )
        found[state] = (path, prefix)
    return found


def coverage(db, weights):
    # A plan can have different evidence across counties. Count it only once.
    rows = db.execute("""with linked as (
        select distinct county,network from prices
    )
    select year,plan_id,bool_or(evidence='exact' and l.network is not null),
           count(distinct county),count(distinct county) filter(l.network is not null)
    from plans p left join linked l using(county,network)
    group by year,plan_id""").fetchall()
    exact = set()
    inferred = set()
    prior = 0
    pairs = matched = 0
    for year, pid, strong, n, priced in rows:
        if year == 2026:
            prior += int(priced > 0)
            continue
        require(year == 2027, "Unknown catalog year")
        pairs += n
        matched += priced
        if priced:
            (exact if strong else inferred).add(pid)
    return {
        "priced_2026": prior,
        "exact_2027": len(exact),
        "inferred_only_2027": len(inferred),
        "county_plan_pairs_2027": pairs,
        "priced_pairs_2027": matched,
        "exact_member_months": sum(weights.get(pid, 0) for pid in exact),
        "inferred_only_member_months": sum(weights.get(pid, 0) for pid in inferred),
    }


def report():
    index = json.loads((DEST / "index.json").read_bytes())
    states = index["states"]
    require(
        index["version"] == VERSION
        and set(states)
        == set(json.loads(Path("site/us/data/states.json").read_bytes())) - {"WA"},
        "Catalog scope",
    )
    verified = receipts(states)
    weights = defaultdict(dict)
    for row in read("parity20/filings-2027"):
        state, pid = row["state"], row["hios_id"]
        require(row["year"] == "2027" and pid not in weights[state], "Ambiguous filing")
        weights[state][pid] = int(row["projected_member_months"])
    with duckdb.connect(config={"threads": 2, "max_temp_directory_size": "0GB"}) as db:
        for state in sorted(states, key=lambda s: -sum(weights[s].values())):
            base = {
                "state": state,
                "projected_member_months": sum(weights[state].values()),
                "filings": len(weights[state]),
            }
            if state not in verified:
                yield dict(**base, status="no verified price release")
                continue
            path, prefix = verified[state]
            for name in ("plans", "prices"):
                db.read_parquet(str(path / (name + ".parquet"))).create_view(
                    name, replace=True
                )
            yield dict(
                **base,
                status="verified",
                **coverage(db, weights[state]),
                price_index="https://data.benefitpredict.org/" + prefix + "index.json",
            )


if __name__ == "__main__":
    rows = list(report())
    writer = csv.DictWriter(
        sys.stdout, fieldnames=list(dict.fromkeys(key for row in rows for key in row))
    )
    writer.writeheader()
    writer.writerows(rows)
