"""Bounded MT office-term review. Singleton self-billing NPI is not an organization link."""

import gzip
import hashlib
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import OUT, REG, ROLES, wa
from scripts.marketplace_basket import basket
from scripts.marketplace_discovery import DEST
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

IDS = {
    "32225MT009" + suffix
    for suffix in ("0001", "0004", "0005", "0006", "0010", "0011", "0012")
}
DIRECTORY = ROOT / "raw/parity20/clinicians-d61290c2d600d6f5"
SHA = "c542ec8154295f8b7d59c7b1d05edd98ba75aa5fc6d0e9ea8356f777a7dfc75f"


def matches(r, city, postal):
    if r["type"] != "INDIVIDUAL" or r["last_updated_on"] != "2026-09-14":
        return False
    if not any(
        a["state"] == "MT"
        and str(a["zip"])[:5] == postal
        and a["city"].upper().strip() == city.upper().strip()
        for a in r["addresses"]
    ):
        return False
    tiers = {
        (p["plan_id"], p["network_tier"])
        for p in r["plans"]
        if p["plan_id_type"] == "HIOS-PLAN-ID"
        and 2027 in p["years"]
        and p["plan_id"] in IDS
    }
    return tiers == {(pid, "PREFERRED") for pid in IDS}


def amount(p):
    if not (
        p["billing_class"] == "professional"
        and p["setting"] == "outpatient"
        and "11" in p["service_code"]
        and p["negotiated_type"] == "negotiated"
        and p["expiration_date"] == "9999-12-31"
        and not p.get("billing_code_modifier")
        and not p.get("additional_information")
    ):
        return None
    c = p["negotiated_rate"] * 100
    return int(c) if c > 0 and int(c) == c else None


def verify(path, roster, rules):
    with gzip.open(path) as f:
        header = {}
        for prefix, event, value in ijson.parse(f):
            if prefix == "provider_references":
                break
            if event == "string":
                header[prefix] = value
        require(
            header["last_updated_on"] == "2026-12-01"
            and header["reporting_entity_name"] == "mountain-health-co-op",
            "Issuer/date drift",
        )
    refs = defaultdict(set)
    with gzip.open(path) as f:
        for ref in ijson.items(f, "provider_references.item"):
            for group in ref["provider_groups"]:
                tin = group["tin"]
                n = str(tin["value"])
                if (
                    tin["type"] == "npi"
                    and list(map(str, group["npi"])) == [n]
                    and n in roster
                ):
                    refs[ref["provider_group_id"]].add(n)
    prices = defaultdict(set)
    with gzip.open(path) as f:
        for item in ijson.items(f, "in_network.item"):
            code = item["billing_code"]
            if (
                code not in rules
                or item["billing_code_type"] != "CPT"
                or item["negotiation_arrangement"] != "ffs"
            ):
                continue
            for group in item["negotiated_rates"]:
                for p in group["negotiated_prices"]:
                    cents = amount(p)
                    if cents is None:
                        continue
                    for gid in group["provider_references"]:
                        for n in refs[gid]:
                            county, tax = roster[n]
                            for role in rules[code]:
                                if any(
                                    t.startswith(prefix)
                                    for t in tax.split()
                                    for prefix in ROLES[role]
                                ):
                                    prices[n, county, code, role].add(cents)
    return prices


def audit(db):
    rows = db.execute(
        "select b.sha,a.path from billing_review b join asset a using(sha) where markets='MT'"
    ).fetchall()
    require(len(rows) == 130, "Review cohort drift")
    require(hashfile(DIRECTORY) == SHA, "Directory changed")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "300MB", "max_temp_directory_size": "0GB"}
    ) as d:
        records = d.execute(
            """select distinct sha,npi,postal,city,county,tax from
        (select split_part(filename,'/',-2) sha,npi from read_parquet(?,filename=true) where tin=npi)
        join read_parquet(?) using(npi) where state='MT' and kind='1' and regexp_full_match(county,'30[0-9]{3}')""",
            [
                [str(OUT / h / "providers.parquet") for h, _ in rows],
                str(REG / "registry.parquet"),
            ],
        ).fetchall()
        people = {r[1] for r in records}
        entries = defaultdict(list)
        with DIRECTORY.open("rb") as f:
            for r in ijson.items(f, "item"):
                if str(r["npi"]) in people:
                    entries[str(r["npi"])].append(r)
        sites = defaultdict(dict)
        for h, n, p, c, county, tax in records:
            if any(matches(r, c, p) for r in entries[n]):
                sites[h][n] = (county, tax)
        subset = sorted(
            r[0]
            for r in d.execute(
                """select distinct split_part(filename,'/',-2) from read_parquet(?,filename=true) where negotiated_type='negotiated' and contains(service_codes,'11') and billing_class='professional'""",
                [[str(OUT / h / "rates.parquet") for h in sites]],
            ).fetchall()
        )
    require(
        hashlib.sha256("".join(subset).encode()).hexdigest()
        == "ef8c3e5e3042f8e3d24aff9d5b8d412394bffefc07f672beec8e396ac83cea64",
        "Pilot scope drift",
    )
    rules = {
        c: {
            role
            for role, mod, places in wa.rules("CPT", c)
            if not mod and "11" in places and role in ROLES
        }
        for c, *_ in basket()
        if c.isdigit() and len(c) == 5
    }
    offers = set(
        db.execute(
            "select plan,county from offering where issuer='32225' and basis='exact'"
        )
    )
    all_prices = defaultdict(set)
    for h in subset:
        path = Path(dict(rows)[h])
        require(hashfile(path) == h, "Raw part changed")
        ids = {
            r[0]
            for r in db.execute(
                "select plan from evidence where sha=? and basis='exact'", (h,)
            )
        } & IDS
        for (n, county, code, role), values in verify(path, sites[h], rules).items():
            for pid in ids:
                if (pid, county) in offers:
                    all_prices[pid, county, code, role, n].update(values)
    clean = {k for k, v in all_prices.items() if len(v) == 1}
    return {
        "directory_files": len(sites),
        "office_files": len(subset),
        "unambiguous_rows": len(clean),
        "conflicts": len(all_prices) - len(clean),
        "npis": len({k[-1] for k in clean}),
        "pairs": len({k[:2] for k in clean}),
        "units": len({k[:3] for k in clean}),
        "admitted": 0,
        "hold": "Self-billing individual NPI only. No independent billing organization linkage.",
    }


if __name__ == "__main__":
    with sqlite3.connect(
        (DEST / "inventory.sqlite").as_uri() + "?mode=ro", uri=True
    ) as db:
        print(json.dumps(audit(db)))
