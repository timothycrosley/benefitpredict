"""Additional inferred routes from the reviewed 2027 county examples."""

import csv
import hashlib
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

from scripts.national_batch import OUT
from scripts.national_prices import BASE

# Reviewed against national_market_rates, national_networks, national_partner_rates
# and the Wellmark and Avera schedules. No general issuer fallback.
APPROVED = {
    "PA": {"OSCPA024"},
    "NJ": {"OSCNJ002"},
    "OR": {"ORVN", "ORCN", "OLHP"},
    "RI": {"BCBSRIDRP1", "BCBSRIBDA1", "BCBSRIBCD1"},
    "SD": {"WMKSD", "AVERASDConnectPlus", "AVERASDDirectConnect"},
}
DIRECTORY = Path("site/us/prices/networks")


def applies(state, row, pid, network, name):
    if row.get("schedule") not in APPROVED.get(state, ()):
        return False
    if any(
        row.get(k)
        for k in ("benchmarkOnly", "facilityOnly", "derived", "network", "parts")
    ):
        return False
    if row.get("requiredNetwork") and row["requiredNetwork"] != network:
        return False
    if "planNetworks" in row and row["planNetworks"].get(pid) != network:
        return False
    if not (name or "").startswith(row.get("requiredNamePrefix", "")):
        return False
    if state in {"NJ", "PA"}:
        return not network and pid[:10] in row.get("products", [])
    return pid in row.get("plans", [])


def supplement(db, state, snapshot):
    if state not in APPROVED:
        return set()
    sources = defaultdict(set)
    with Path("build/pricecheck19/sources.csv").open() as f:
        for r in csv.DictReader(f):
            sources[r["source_without_query"]].add(r["sha256"])
    eligible = defaultdict(list)
    for county, pid, network, name in db.execute("""
        select distinct county,plan_id,network_name,name from plans
        where network is null and year=2027""").fetchall():
        eligible[county].append((pid, network, name))
    links = set()
    changes = []
    for county, plans in eligible.items():
        path = DIRECTORY / (county + ".json")
        if not path.is_file():
            continue
        matches = defaultdict(set)
        for row in json.loads(path.read_bytes()):
            if row.get("schedule") not in APPROVED[state]:
                continue
            hashes = sources.get(row.get("source", "").split("?")[0], set())
            if len(hashes) != 1:
                continue
            h = next(iter(hashes))
            if not (BASE / state / (h + ".parquet")).is_file():
                continue
            meta = json.loads((OUT / h / "meta.json").read_bytes())
            updated = date.fromisoformat(row["date"])
            if (
                meta.get("last_updated_on") != row["date"]
                or not 0 <= (snapshot - updated).days <= 365
                or not meta["checks"]
                or any(c["missing_rosters"] for c in meta["checks"])
            ):
                continue
            schedule = row["schedule"]
            key = hashlib.sha256(f"{state}/2027/{schedule}/{h}".encode()).hexdigest()[
                :20
            ]
            for pid, network, name in plans:
                if applies(state, row, pid, network, name):
                    matches[pid].add((key, h, updated))
        for pid, choices in matches.items():
            if len(choices) == 1:
                key, h, updated = next(iter(choices))
                changes.append((county, pid, key))
                links.add((key, h, updated, "provider scope unverified"))
    if changes:
        db.execute(
            "create temp table supplements(county varchar,plan_id varchar,net varchar)"
        )
        db.executemany("insert into supplements values (?,?,?)", sorted(changes))
        db.execute("""update plans p set network=s.net,evidence='inferred county schedule'
            from supplements s where p.county=s.county and p.plan_id=s.plan_id
            and p.year=2027 and p.network is null""")
        db.executemany("insert into files values(?,?,?,?)", sorted(links))
    return links
