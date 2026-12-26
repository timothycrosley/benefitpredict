"""One coordinated serial read of the retained Preferred Blue PPO parts."""

import argparse
import csv
import gzip
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import ROLES, wa
from scripts.discovery_fhcp import REGISTRY_SHA
from scripts.discovery_ky import digest, require
from scripts.discovery_ok import CODES

HEADER = "Preferred Blue PPO"
ISSUER = "Blue Cross Blue Shield of North Dakota"
ROLES_BY_CODE = {
    code: {
        role
        for role, mod, places in wa.rules("CPT", code)
        if not mod and "11" in places and role in ROLES
    }
    for code in wa.ALLCAT | set(CODES) | {"99385", "99386", "99396", "99397", "99387"}
    if code.isdigit()
}
FIELDS = [
    "part",
    "group_id",
    "billing_key",
    "npi",
    "county",
    "role",
    "code",
    "modifier",
    "pos",
    "setting",
    "basis",
    "expiry",
    "cents",
]


def registry(root):
    p = root / "staging/national-providers-20261220/registry.parquet"
    require(digest(p) == REGISTRY_SHA, "Mixed registry vintage")
    out = defaultdict(set)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "84MB", "temp_directory": ""}
    ) as db:
        db.execute("create temp table roles(role varchar,prefix varchar)")
        db.executemany(
            "insert into roles values (?,?)",
            [
                (r, prefix)
                for r in set.union(*ROLES_BY_CODE.values())
                for prefix in ROLES[r]
            ],
        )
        rows = db.execute(
            """select distinct npi,county,role from (
   select npi,county,unnest(string_split(tax,' ')) spec from read_parquet(?)
   where state='ND' and kind='1' and regexp_full_match(county,'38[0-9]{3}') and regexp_full_match(npi,'1[0-9]{9}'))
   join roles on starts_with(spec,prefix)""",
            [str(p)],
        ).fetchall()
        for n, c, r in rows:
            out[int(n)].add((c, r))
    require(out, "No ND clinician registration")
    return out


def price(code, p):
    basis = p.get("negotiated_type")
    pos = p.get("service_code") or []
    mods = p.get("billing_code_modifier") or []
    if not (
        p.get("billing_class") == "professional"
        and basis == "negotiated"
        and p.get("setting") in ("outpatient", "both")
        and p.get("expiration_date", "") >= "2027-01-01"
        and "11" in pos
        and p.get("additional_information") in (None, "", "null")
        and (not mods or mods == ["AF"] and code in ("99204", "99214"))
    ):
        return
    amount = Decimal(p["negotiated_rate"]) * 100
    if amount.is_finite() and amount >= 20 and int(amount) == amount:
        return (
            code,
            ",".join(mods),
            ",".join(sorted(pos)),
            p["setting"],
            basis,
            p["expiration_date"],
            int(amount),
        )


def attach(ref, sites, keys, counters):
    require(ref["network_name"] == [HEADER], "A network label changed")
    result = set()
    for group in ref["provider_groups"]:
        tin = group["tin"]
        value = str(tin["value"])
        counters["tin_" + tin["type"]] += 1
        if (
            tin["type"] != "ein"
            or not re.fullmatch("[0-9]{2}-?[0-9]{7}", value)
            or not int(value.replace("-", ""))
        ):
            continue
        value = value.replace("-", "")
        for n in group["npi"]:
            if str(n).isdigit() and int(n) in sites:
                # Alias is local to this run. Do not retain the actual billing identifier.
                key = keys.setdefault(value, len(keys) + 1)
                result.add((key, int(n)))
    return result


def scan(stream, part, sites, keys, writer):
    counters = Counter()
    references = {}
    header = {}
    terms = defaultdict(set)
    signatures = Counter()
    obj = None
    current = {}
    for prefix, event, value in ijson.parse(stream):
        if prefix in ("last_updated_on", "reporting_entity_name", "version"):
            header[prefix] = value
        elif prefix == "provider_references.item" and event == "start_map":
            obj = ijson.ObjectBuilder()
        elif prefix == "in_network.item" and event == "start_map":
            counters["items"] += 1
            current = {}
        elif prefix in (
            "in_network.item.negotiation_arrangement",
            "in_network.item.billing_code",
            "in_network.item.billing_code_type",
        ):
            current[prefix.split(".")[-1]] = value
        elif prefix == "in_network.item.negotiated_rates" and event == "start_array":
            code = current["billing_code"]
            eligible = (
                current["billing_code_type"] == "CPT"
                and current["negotiation_arrangement"] == "ffs"
                and bool(ROLES_BY_CODE.get(code))
            )
            if eligible:
                counters["target_items"] += 1
        elif (
            prefix == "in_network.item.negotiated_rates.item"
            and event == "start_map"
            and eligible
        ):
            obj = ijson.ObjectBuilder()
        if obj is None:
            continue
        obj.event(event, value)
        if prefix == "provider_references.item" and event == "end_map":
            ref = obj.value
            gid = ref["provider_group_id"]
            require(gid not in references, "Duplicate group id")
            references[gid] = attach(ref, sites, keys, counters)
            obj = None
        elif prefix == "in_network.item.negotiated_rates.item" and event == "end_map":
            term = obj.value
            for p in term["negotiated_prices"]:
                signatures[
                    p.get("setting"),
                    p.get("billing_class"),
                    p.get("negotiated_type"),
                    p.get("expiration_date"),
                    bool(p.get("billing_code_modifier")),
                ] += 1
                if match := price(code, p):
                    counters["eligible_prices"] += 1
                    for gid in term.get("provider_references", []):
                        require(gid in references, "Unlinked provider")
                        if references[gid]:
                            terms[gid].add(match)
            obj = None
    require(
        header["reporting_entity_name"] == ISSUER
        and references
        and counters["items"]
        and stream.read(1) == b"",
        "Incomplete file",
    )
    for gid, prices in sorted(terms.items()):
        for org, npi in sorted(references[gid]):
            for county, role in sorted(sites[npi]):
                for match in sorted(prices):
                    if role in ROLES_BY_CODE[match[0]] and (
                        not match[1] or role == "specialist"
                    ):
                        writer.writerow((part, gid, org, npi, county, role, *match))
                        counters["rows"] += 1
    return {
        "header": header,
        "network": HEADER,
        "groups": len(references),
        "counts": counters,
        "signatures": [[list(sig), n] for sig, n in signatures.most_common()],
    }


class HashReader:
    def __init__(self, f):
        self.f = f
        self.sha = hashlib.sha256()

    def read(self, size=-1):
        data = self.f.read(size)
        self.sha.update(data)
        return data


def run(root, folder):
    route = json.loads((folder / "review.json").read_bytes())
    require(
        len(route["parts"]) == 10 and route["product"] == "37160ND241", "Review route"
    )
    keys = {}
    sites = registry(root)
    reports = {}
    os.umask(0o077)
    with gzip.open(folder / "evidence.csv.gz", "xt", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        for number, part in enumerate(route["parts"], 1):
            sha = part["sha256"]
            src = root / "archive/blobs" / sha[:2] / (sha + ".gz")
            require(src.stat().st_size == part["bytes"], "Changed size")
            with src.open("rb") as raw:
                source = HashReader(raw)
                with gzip.GzipFile(fileobj=source) as stream:
                    report = scan(stream, number, sites, keys, writer)
                    report["expanded_bytes"] = stream.tell()
                require(source.sha.hexdigest() == sha, "File digest mismatch")
            reports[str(number)] = {**report, "sha256": sha}
            print(number, report["counts"], flush=True)
            (folder / "terms.json").write_text(
                json.dumps(
                    {
                        "parts": reports,
                        "complete": number == 10,
                        "registry": REGISTRY_SHA,
                        "route": digest(folder / "review.json"),
                    },
                    sort_keys=True,
                    indent=2,
                )
                + "\n"
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", type=Path)
    run(**vars(parser.parse_args()))
