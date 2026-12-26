"""Private Georgia first-service holds with separate admission and agency evidence."""

import csv
import hashlib
import json
import tempfile
from collections import Counter
from compression import zstd
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.national_breadth import STAGE
from scripts.national_prices import BASE
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

INPUTS = {
    "83761": (
        "ga-83761-v1-pzf1cj57",
        "5781e23f0a02aa2a74e71bcd5c2ef4c811d7ff80d93026a84e15dddb33a4fb01",
        "69fa82da2135ef07db40",
    ),
    "60224": (
        "ga-60224-v1-z8sq_q_u",
        "e431392106ab6481fc1f6d8aa1a60d1133f80d90a94cf713094b72876d9f4566",
        "fd88328b95eb2e1761e6",
    ),
}
PRACTICE = "8c2a61b80209802a6ab20a4f36701d6eeff244313d904bd0b69855547eb95e08"
PRICES = "25a7be0f69212877951e5fcdfc4b1e250d870d473a30cdee7521b66dc0561a08"


def hold(issuer, scope, pos):
    if issuer == "60224":
        require(scope == "product only" and not pos, "Unexpected agency scope")
        return "prior variant only, missing setting and POS, agency service territory unverified"
    if scope == "hold absent index ID":
        return "absent from index"
    require(
        issuer == "83761"
        and scope == "exact prior index ID"
        and pos in ("21", "21,51,61"),
        "Unexpected admission scope",
    )
    return (
        "both settings with mixed POS" if pos != "21" else "both settings with POS 21"
    )


def checked(p, digest):
    require(hashfile(p) == digest, "File drift: " + p.name)
    return p


def verify_signatures(issuer, sha, codes):
    blob = ROOT / "archive/blobs" / sha[:2] / sha
    result = Counter()
    if issuer == "60224":
        with ZipFile(checked(blob.with_suffix(".zip"), sha)) as archive:
            (ix,) = [k for k in archive.namelist() if k.endswith("index.json")]
            doc = json.loads(archive.read(ix))
            anchor = "60224GA001000203"
            require(
                doc["plan_id"] == anchor
                and doc["last_updated_on"] == "2026-09-22"
                and len(doc["in_network_files"]) == 10,
                "Agency anchor changed",
            )
            for part in doc["in_network_files"]:
                obj = json.loads(archive.read(part["location"]))
                require(
                    obj["plan_id"] == anchor
                    and len(obj["in_networks"]) == part["in_network_count"],
                    "Agency file drift",
                )
                for r in obj["in_networks"]:
                    if (
                        r["billing_code_type"] != "CPT"
                        or r["billing_code"] not in codes
                        or r["negotiation_arrangement"] != "ffs"
                    ):
                        continue
                    for price in r["negotiated_rates"]:
                        if (
                            price["billing_class"] == "institutional"
                            and price["negotiated_type"] == "fee schedule"
                            and not price.get("billing_code_modifier")
                            and price.get("setting") == ""
                            and not price.get("service_code")
                        ):
                            result[r["billing_code"], ""] += 1
    else:
        source = blob.with_suffix(".json.zst")
        with zstd.open(source, "rb") as stream:
            require(
                hashlib.file_digest(stream, "sha256").hexdigest() == sha,
                "Schedule changed",
            )
        with zstd.open(source, "rb") as stream:
            for r in ijson.items(stream, "in_network.item"):
                code = "MS-DRG-" + r["billing_code"]
                if (
                    r["billing_code_type"] != "MS-DRG"
                    or code not in codes
                    or r["negotiation_arrangement"] != "ffs"
                ):
                    continue
                for unit in r["negotiated_rates"]:
                    for price in unit["negotiated_prices"]:
                        if (
                            price["billing_class"] == "institutional"
                            and price["negotiated_type"] == "negotiated"
                            and not price.get("billing_code_modifier")
                            and price.get("setting") == "both"
                        ):
                            result[code, ",".join(price.get("service_code") or [])] += 1
    return result


def audit(d, issuer):
    name, pin, network = INPUTS[issuer]
    folder = ROOT / "reports/national-coordination/discovery" / name
    meta = json.loads(checked(folder / "manifest.json", pin).read_bytes())
    source = meta["route"]["price_sha256"]
    for table, path in [
        ("plans", STAGE / "GA/plans.parquet"),
        ("basket", ROOT / "reports/basket-5nklk3w3/basket.parquet"),
    ]:
        d.read_parquet(checked(path, meta["inputs"][str(path)])).create_view(table)
    d.read_parquet(checked(STAGE / "GA/prices.parquet", PRICES)).create_view("prices")
    q = d.execute
    q(
        """create temp table missing as select distinct plan_id,county from plans anti join
       (select distinct network,county from prices semi join basket using(code)) p using(network,county)
       where year=2027 and network=? and starts_with(plan_id,?)""",
        [network, issuer + "GA"],
    )
    keys = set(q("select plan_id,county from missing").fetchall())
    require(len(keys) == meta["summary"]["previously_empty"], "Baseline changed")
    with checked(
        folder / "opportunities.csv", meta["files"]["opportunities.csv"]
    ).open() as f:
        rows = list(csv.DictReader(f))
    pairs = set()
    units = set()
    signatures = verify_signatures(
        issuer, source, {c for r in rows for c in r["services"].split("|")}
    )
    for r in rows:
        key = (r["hios_id"], r["county"])
        require(
            (key in keys) == (r["prior_services"] == "0")
            and r["network"] == network
            and r["source_sha256"] == source
            and r["year"] == "2027"
            and r["tier"] == "PREFERRED"
            and r["verified_2027_price"] == "False",
            "Handoff mismatch",
        )
        if key not in keys:
            continue
        if issuer == "83761":
            require(
                (r["scope"] == "exact prior index ID")
                == (key[0] in meta["route"]["index_ids"]),
                "Index scope",
            )
        reason = hold(issuer, r["scope"], r["pos"])
        pairs.add((reason, *key))
        for code in r["services"].split("|"):
            require(signatures[code, r["pos"]] > 0, "Unexpected price signature")
            units.add((reason, *key, code))
    result = {
        "issuer": issuer,
        "source": meta["route"]["price_url"],
        "manifest": pin,
        "directory": meta["directory"],
        "empty": len(keys),
        "hold_offerings": Counter(k[0] for k in pairs),
        "hold_services": Counter(k[0] for k in units),
        "eligible": 0,
    }
    if issuer == "83761":
        files = ROOT / "normalized/national-20261220" / source
        for table in ("providers", "rates", "rate_providers"):
            path = files / (table + ".parquet")
            d.read_parquet(checked(path, meta["inputs"][str(path)])).create_view(table)
        d.read_parquet(
            checked(
                REG / "registry.parquet", meta["inputs"][str(REG / "registry.parquet")]
            )
        ).create_view("registry")
        d.read_parquet(
            checked(BASE / "GA" / (source + ".parquet"), PRACTICE)
        ).create_view("practice")
        n, prospects = q("""select count(distinct npi),count(distinct(plan_id,county))
        from missing join registry using(county) semi join providers using(npi)where state='GA' and kind='1'""").fetchone()
        priced = q(
            """select count(distinct(plan_id,county))from missing join practice using(county)semi join basket using(code)"""
        ).fetchone()[0]
        require(priced == 0, "New professional practice evidence requires review")
        result.update(
            professional_npis=n,
            professional_possible=prospects,
            corroborated_practice_prices=priced,
        )
    return result


def run():
    reports = []
    for issuer in INPUTS:
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "700MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            reports.append(audit(d, issuer))
    print(reports, flush=True)
    with reservation(1000000):
        out = Path(
            tempfile.mkdtemp(
                prefix="ga-institutional-",
                dir=data_directory(ROOT / "reports/national-discovery"),
            )
        )
        (out / "holds.json").write_text(json.dumps(reports, indent=2))
        print(out, flush=True)


if __name__ == "__main__":
    run()
