"""Offline aggregate audit of a permitted Washington OIC Form A TSV against local provider IDs.

No names, addresses, contract IDs or provider-level results are published. Never join this network
file to an insurance plan solely on carrier name or apparent similarity of network labels.
"""
import argparse
import json
import re
from datetime import date, datetime
from pathlib import Path


def active(values, when):
    start, end, term = (datetime.strptime(d, "%m-%d-%Y").date() if d else None for d in values)
    if not start or not end or start > end:
        raise ValueError("Review invalid contract dates")
    return start <= when <= end and (term is None or when < term)


def audit(lines, issuer, network, when, doctors):
    people, orgs, networks, contracts, linked = set(), set(), {}, set(), set()
    widths = {"1": {10}, "2": {13}, "3": {4}, "4": {21, 22}, "5": {12}}
    for number, line in enumerate(lines, 1):
        row = line.rstrip("\r\n").split("\t")
        kind, key = row[0], row[1] if len(row) > 1 else ""
        if len(row) not in widths.get(kind, set()):
            raise ValueError(f"Review record layout on line {number}")
        if kind in {"1", "2"}:
            group = people if kind == "1" else orgs
            if not re.fullmatch(r"\d{10}", key) or key in group:
                raise ValueError(f"Invalid or duplicate identifier on line {number}")
            group.add(key)
        elif kind == "3":
            if row[3] != issuer or key in networks or not row[2] or not key.isdigit():
                raise ValueError(f"Review issuer or network on line {number}")
            networks[key] = row[2]
        elif key not in networks:
            raise ValueError(f"Unknown network on line {number}")
        elif kind == "4":
            if row[2] not in people or row[3] not in orgs:
                raise ValueError(f"Unknown practitioner or organization on line {number}")
            if networks[key] == network and active(row[5:8], when):
                contracts.add((row[2], row[3]))
        else:
            if row[2] not in orgs:
                raise ValueError(f"Unknown organization on line {number}")
            if networks[key] == network and active(row[4:7], when):
                linked.add(row[2])
    if list(networks.values()).count(network) != 1 or not contracts or not linked:
        raise ValueError("Require one exact network with active practitioner and organization records")
    current = {npi for npi, org in contracts if org in linked}
    return dict(asOf=when.isoformat(), activeOrganizations=len(linked), activePractitioners=len(current),
                localProviderOverlap=len(current & doctors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--issuer", required=True, help="WAOIC identifier")
    parser.add_argument("--network", required=True, help="Exact submitted network name")
    parser.add_argument("--date", required=True, type=date.fromisoformat, help="Service date within the report month")
    args = parser.parse_args()
    from benefitpredict.regions.wa import wa_data_root

    local = json.loads((wa_data_root() / "king/data/doctors.json").read_text())
    with args.file.open(encoding="utf-8-sig") as source:
        print(json.dumps(audit(source, args.issuer, args.network, args.date, {r[0] for r in local["doctors"]})))
