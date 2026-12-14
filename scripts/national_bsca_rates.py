"""Blue Shield of California individual PPO and Trio outpatient prices."""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from national_moda import records
from national_rates import CODES
from national_sparq_rates import fetch, individual

from benefitpredict.warehouse import run_rust_ingest

BASE = (
    "https://mrf.healthsparq.com/bsca-egress.nophi.kyruushsq.com/prd/mrf/BSCA_I/BSCA/"
)
INDEX = BASE + "latest_metadata.json"
ENTITY = "Blue Shield of California"
NETWORKS = {
    "PPO": ("1217_EPPO ACO DMHC", "Exclusive PPO for IFP"),
    "HMO": ("1224_IFP ACO HMO", "TRIO HMO for IFP"),
}


def fingerprint(folder):
    """Check all retained price, location and provider links, independent of rate order."""
    digest = hashlib.sha256()
    with duckdb.connect(config={"threads": 3}) as db:
        for query, names in (
            ("SELECT * FROM read_parquet(?)", ["providers"]),
            (
                """SELECT * EXCLUDE(rate_group_id) FROM read_parquet(?)
               JOIN read_parquet(?) USING(rate_group_id)""",
                ["rates", "rate_providers"],
            ),
        ):
            params = [str(folder / (name + ".parquet")) for name in names]
            # Encoded, ordered rows make the digest reproducible across files
            # with different internal rate IDs and different row orders.
            cursor = db.execute(
                f"SELECT to_json(t) FROM ({query}) t ORDER BY ALL", params
            )
            while chunk := cursor.fetchmany(16384):
                digest.update("".join(row[0] for row in chunk).encode())
    return digest.hexdigest()


def products(site, kind):
    result = defaultdict(dict)
    archive = json.loads((site / "data/CA.json").read_bytes())
    for county, (_, _, key) in archive.items():
        prior = json.loads((site / "data/CA" / f"{key}.json").read_bytes())["plans"]
        names = {
            p["id"]: p["name"]
            for p in prior
            if p["id"].startswith("70285CA")
            and p["type"] == kind
            and p["issuer"]
            == "California Physicians' Service, dba Blue Shield of California"
            and p["network"] == NETWORKS[kind][1]
        }
        for p in json.loads((site / "data/CA27" / f"{county}.json").read_bytes())[
            "plans"
        ]:
            if (
                p["type"] == kind
                and p["issuer"] == "Blue Shield " + kind
                and names.get(p["id"]) == p["name"]
            ):
                result[county][p["id"]] = p["name"]
    return result


def files(meta, month, kind, matches):
    number = NETWORKS[kind][0].split("_")[0]
    expected = set()
    for plans in matches.values():
        for pid, name in plans.items():
            for variant in ("70", "73", "87", "94"):
                expected.add((pid[:10], name.replace("Silver 70", "Silver " + variant)))
    found = {}
    for p, day, path in individual(meta, month, ENTITY, "IN_NETWORK_RATES"):
        match = re.fullmatch(r"Blue Shield (.+) JAN\d{2}", p["planName"])
        if not match or (p["planId"], match[1]) not in expected:
            continue
        filename = f"{day}_{number}-{p['planName'].replace(' ', '-')}_Blue-Shield-of-California.json.gz"
        if Path(path).name != filename:
            continue
        key = (p["planId"], match[1])
        if key in found and found[key] != (day, path):
            raise ValueError("Multiple California files for " + str(key))
        found[key] = (day, path)
    if not expected or expected != found.keys():
        raise ValueError(f"Missing California {kind} files {expected - found.keys()}")
    return sorted(set(found.values()))


def bsca_rates(cache, download, site, month):
    root = cache / "bsca"
    root.mkdir(exist_ok=True, parents=True)
    meta = json.loads(fetch(root, INDEX, download, True).read_bytes())
    for kind, (header, _) in NETWORKS.items():
        matches = products(site, kind)
        ids = {pid for plans in matches.values() for pid in plans}
        # Use one schedule only after comparing all products, including each
        # Silver cost-sharing variant. A mismatch stops publication for review.
        reference = None
        for day, path in files(meta, month, kind, matches):
            with TemporaryDirectory(dir=root) as tmp:
                folder = Path(tmp)
                stats = run_rust_ingest(
                    fetch(root, BASE + path, download),
                    folder,
                    codes=list(CODES),
                    expected_network=header,
                    outpatient_only=True,
                )
                if (
                    stats["reporting_entity_name"] != ENTITY
                    or stats["last_updated_on"] != day
                    or not stats["provider_rows"]
                ):
                    raise ValueError(path)
                signature = day, fingerprint(folder)
                print("BSCA", path, signature[1][:12], flush=True)
                if reference is not None:
                    if signature != reference:
                        raise ValueError(
                            "California network split requires review " + path
                        )
                    continue
                reference = signature
                count = 0
                for county, summary, groups in records(
                    folder,
                    cache,
                    "CA",
                    ids,
                    site,
                    supplement=True,
                    universal=True,
                    unique_only=True,
                    fee_fallback=True,
                    urgent=True,
                ):
                    linked = sorted(
                        set(summary["plans"]) & matches.get(county, {}).keys()
                    )
                    if not linked or not summary["related"]:
                        continue
                    summary.update(
                        plans=linked,
                        schedule="BSCA" + kind,
                        carrier=ENTITY + " · " + kind,
                        issuerNetwork=True,
                        networkName=header,
                        date=day,
                        index=INDEX,
                    )
                    yield county, summary, groups
                    count += 1
                if not count:
                    raise ValueError("No California provider matches for " + kind)
