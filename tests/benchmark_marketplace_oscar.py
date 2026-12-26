"""Offline Oscar 2027 network identifiers vs December 2026 product schedules."""

import argparse
import csv
import hashlib
import io
import json
import sqlite3
import zipfile
from collections import Counter, defaultdict
from compression import zstd
from contextlib import closing
from pathlib import Path

import duckdb

from scripts.marketplace_benchmark_check import snapshot
from scripts.marketplace_ne_plans import INPUTS, RAW
from scripts.marketplace_oscar_tx_expand import NETWORKS, route
from scripts.marketplace_oscar_tx_rates import BASE, INDEX, PANELS, blob, routes
from scripts.national_catalog import encode
from scripts.national_verify import require
from scripts.wa_storage import ROOT, reservation


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def networks(db):
    path = blob(INDEX)
    require(path.resolve() == path and path.stat().st_size < 20000, "Index size")
    with zstd.open(path, "rb") as f:
        data = f.read(5_000_001)
    require(len(data) <= 5_000_000 and digest(data) == INDEX, "Index drift")
    tx = routes(json.loads(data))
    expected = {}
    for tag, net in [("FL066", "FLN002"), ("FL070", "FLN003")]:
        _label, name, key, products, sha, *_ = NETWORKS[tag]
        url, hold = route(tag)
        require(
            hold == (["21525FL001"] if tag == "FL066" else []),
            "Unexpected ambiguous product",
        )
        require(
            url == BASE + "20261201-oscar-" + tag[2:] + "-in-network.json",
            "Unexpected URL",
        )
        expected[net] = tag[2:], name, key, products, sha, url
    for tag, net in [("HMO", "TXN002"), ("EPO", "TXN001")]:
        product, key, num, sha = PANELS[tag]
        expected[net] = num, "Individual Texas " + tag, key, [product], sha, tx[tag]
    result = {}
    for row in records("network"):
        net = row["NetworkId"]
        num, name, key, products, sha, url = expected[net]
        directory = f"https://www.hioscar.com/search/?networkId={num}&year=2027"
        require(
            net not in result
            and row["NetworkURL"] == directory
            and row["NetworkName"] == name
            and row["SourceName"] == "HIOS",
            "Network definition drift",
        )
        require(
            db.execute("select sha from source where url=?", (url,)).fetchall()
            == [(sha,)],
            "Source mismatch",
        )
        require(
            key
            == digest(
                encode([row["StateCode"], "2027", row["IssuerId"], net, name, [sha]])
            )[:20],
            "Catalog key drift",
        )
        result[net] = {
            "name": name,
            "network": key,
            "directory": directory,
            "rate_url": url,
            "products": products,
            "sha": sha,
        }
    require(result.keys() == expected.keys(), "Missing network")
    return result


def records(name):
    path = RAW / f"{name}-puf.zip"
    require(path.resolve() == path and path.stat().st_size < 1000000, "Unsafe PUF")
    raw = path.read_bytes()
    require(digest(raw) == INPUTS[path], "PUF drift")
    with zipfile.ZipFile(io.BytesIO(raw)) as z, z.open(name + "-puf.csv") as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
            if (row["BusinessYear"], row["MarketCoverage"], row["DentalOnlyPlan"]) == (
                "2027",
                "Individual",
                "No",
            ) and (row["StateCode"], row["IssuerId"]) in {
                ("TX", "20069"),
                ("FL", "21525"),
            }:
                yield row


def plans(db, panels):
    ids = {}
    variants = defaultdict(set)
    for row in records("plan-attributes"):
        pid = row["StandardComponentId"]
        net = row["NetworkId"]
        if row["QHPNonQHPTypeId"] not in ("Both", "On the Exchange"):
            continue
        require(
            row["HIOSProductId"] == pid[:10] and pid[:10] in panels[net]["products"],
            f"Unexpected product {pid}",
        )
        require(
            ids.setdefault(pid, net) == net and row["PlanId"].startswith(pid + "-"),
            "Variant network disagreement",
        )
        variants[pid].add(row["PlanId"])
    results = Counter()
    matched = set()
    held = set()
    for st, issuer in [("FL", "21525"), ("TX", "20069")]:
        for pid, key, name, basis, county in db.execute(
            "select plan,network,name,basis,county from offering where state=? and issuer=?",
            (st, issuer),
        ):
            net = ids[pid]
            require(
                pid + "-01" in variants[pid]
                and key == panels[net]["network"]
                and name == panels[net]["name"]
                and basis == "network-name match",
                f"Offering mismatch {pid}",
            )
            matched.add(pid)
            results[net + " " + pid[:10]] += 1
            if (
                net == "FLN002"
                and pid.startswith("21525FL001")
                and pid != "21525FL0010045"
            ):
                held.add((pid, county))
    require(
        results
        == {
            "FLN002 21525FL001": 264,
            "FLN002 21525FL002": 440,
            "FLN003 21525FL001": 168,
            "TXN001 20069TX010": 686,
            "TXN002 20069TX051": 196,
        },
        "Unexpected listing scope",
    )
    return {
        "counts": dict(results),
        "plans": len(matched),
        "variants": sum(len(variants[p]) for p in matched),
    }, held


def peer_check(held):
    folder = ROOT / "reports/national-discovery/oscar-fl-15n2_3jo"
    witnesses = {
        "held": (
            "hold/FL066-supported.parquet",
            "9d75885884853ac62f472ce75a8acf485e890c3083f393da98da98514edd53ca",
        ),
        "broad": (
            "FL070-supported.parquet",
            "b71227cff51d646a2e65c0ed9da77a83060f23f58e9423a85cd5de2deeea8c0d",
        ),
        "standard": (
            "FL066-supported.parquet",
            "ad1bddc8b3a3217a9721e93cbf9a51f737be0c6a1613df0ae06ed9c95f6d2b66",
        ),
    }
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "256MB", "max_temp_directory_size": "0GB"}
    ) as d:
        q = d.execute
        for name, (filename, sha) in witnesses.items():
            path = folder / filename
            require(
                path.resolve() == path
                and path.stat().st_size < 200000
                and digest(path.read_bytes()) == sha,
                "Witness drift",
            )
            d.read_parquet(str(path)).create_view(name)
        require(
            set(q("select distinct plan_id,county from held").fetchall()) == held,
            "Held panel drift",
        )
        q("""create temp table collisions as select npi,county,role,code from held
              group by all having count(distinct cents)>1""")
        return {
            "eligible_for_review": len(held),
            "held_units": q(
                "select count(distinct (plan_id,county,code)) from held"
            ).fetchone()[0],
            "held_npis": q("select count(distinct npi) from held").fetchone()[0],
            "other_standard_npis": q(
                "select count(distinct npi) from held semi join standard using(npi)"
            ).fetchone()[0],
            "broad_matching_npis": q(
                "select count(distinct npi) from held semi join broad using(npi,county,role,code)"
            ).fetchone()[0],
            "npi_county_role_code_conflicts": q(
                "select count(*) from collisions"
            ).fetchone()[0],
            "exposed_units": q(
                "select count(distinct (plan_id,county,code)) from held semi join collisions using(npi,county,role,code)"
            ).fetchone()[0],
            "min_expiry": str(q("select min(expires) from held").fetchone()[0]),
        }


def check(review):
    with reservation(0):
        require(
            review.resolve().parent == ROOT / "staging/national-coverage",
            "Expected an isolated review",
        )
        before = snapshot(review)
        with closing(sqlite3.connect(before[0], uri=True)) as db:
            db.execute("pragma query_only=on")
            db.execute("pragma temp_store=memory")
            mapping = networks(db)
            summary, held = plans(db, mapping)
            peers = peer_check(held)
        require(snapshot(review) == before, "Inventory changed")
        return {
            "verified_gains": 0,
            "product_routes": mapping,
            "plans": summary,
            "screen": peers,
            "hold": "December product schedule only. Recheck full raw NPI, billing, terms, specialty, location, and competing rates before reuse. Exclude 21525FL0010045.",
        }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("review", type=Path)
    print(json.dumps(check(p.parse_args().review), indent=2))
