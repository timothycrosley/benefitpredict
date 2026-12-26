"""Optional direct audit of CommunityCare CPT terms. Decodes a full member serially."""

import argparse
import json
from collections import Counter
from io import BufferedReader
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.discovery_ky import digest, require
from scripts.discovery_ok import CODES, PARQUET, SHA, triples


def objects(stream, stats):
    """Parse the entire member, including any multiple items on a physical line."""
    with BufferedReader(stream, buffer_size=750000) as reader:
        header, sep, _ = reader.peek(750000).partition(b'"in_network"')
        require(sep, "Unrecognized header")
        providers = triples(
            json.loads(header.rstrip().rstrip(b",") + b"}")["provider_references"]
        )
        stats["groups"] = len(providers)
        stats["classes"] = Counter()
        for item in ijson.items(reader, "in_network.item"):
            kind = item["billing_code_type"]
            stats["classes"][kind] += 1
            if kind == "CPT" and item["billing_code"] in CODES:
                yield item
        require(
            reader.read(1) == b"" and reader.tell() == stats["bytes"],
            "Member incomplete",
        )


def collect(items):
    signatures = Counter()
    prices = Counter()
    other = Counter()
    objects_by_code = Counter()
    fields = Counter()
    for item in items:
        code = item["billing_code"]
        objects_by_code[code] += 1
        for term in item["negotiated_rates"]:
            for p in term["negotiated_prices"]:
                for k in p:
                    fields[k] += 1
                signature = {
                    "arrangement": item["negotiation_arrangement"],
                    "version": item["billing_code_type_version"],
                    "class": p["billing_class"],
                    "basis": p["negotiated_type"],
                    "setting": p.get("setting"),
                    "expires": p.get("expiration_date"),
                    "modifiers": p.get("billing_code_modifier"),
                    "service": p.get("service_code"),
                    "extra_info": bool(p.get("additional_information")),
                }
                signatures[json.dumps(signature, sort_keys=True)] += 1
                n = p["negotiated_rate"] * 100
                if (
                    p["billing_class"] == "professional"
                    and p["negotiated_type"] == "fee schedule"
                    and not p.get("billing_code_modifier")
                    and not p.get("service_code")
                    and n >= 20
                    and n == int(n)
                ):
                    for gid in term["provider_references"]:
                        prices[gid, code, int(n)] += 1
                else:
                    other[code] += 1
                require(
                    len(prices) <= 100000 and len(signatures) <= 500,
                    "Unexpected cardinality",
                )
    return prices, {
        "price_fields": fields,
        "other_terms": other,
        "objects_by_code": objects_by_code,
        "signatures": [
            dict(json.loads(s), count=n) for s, n in sorted(signatures.items())
        ],
    }


def normalized(root):
    base = root / "normalized/national-20261220" / SHA
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "128MB",
            "temp_directory": "",
            "preserve_insertion_order": "false",
        }
    ) as db:
        for table in ("rates", "rate_providers"):
            src = base / (table + ".parquet")
            require(digest(src) == PARQUET[table], "Changed " + table)
            db.read_parquet(str(src)).create_view(table)
        return Counter(
            db.execute(
                """with targets as (
            select rate_group_id,billing_code as code,round(negotiated_rate*100)::bigint cents
            from rates where billing_code_type='CPT' and billing_code in (from unnest(?))
            and billing_class='professional' and negotiated_type='fee schedule' and modifiers='' and service_codes=''
            and isfinite(negotiated_rate) and negotiated_rate>=0.20 and abs(negotiated_rate*100-round(negotiated_rate*100))<1e-7)
            select provider_group_id,code,cents from targets join rate_providers using(rate_group_id)""",
                [list(CODES)],
            ).fetchall()
        )


def run(root):
    path = root / "archive/blobs" / SHA[:2] / (SHA + ".zip")
    require(digest(path) == SHA, "Unexpected archive")
    stats = {"sha256": SHA}
    with ZipFile(path) as z:
        (member,) = z.infolist()
        stats["bytes"] = member.file_size
        with z.open(member) as f:
            prices, report = collect(objects(f, stats))
            require(stats["groups"] == 1378 and prices, "Missing raw terms")
    expected = normalized(root)
    return (
        stats
        | report
        | {
            "raw_group_code_amount_rows": prices.total(),
            "normalized_group_code_amount_rows": expected.total(),
            "raw_only": (prices - expected).total(),
            "normalized_only": (expected - prices).total(),
        }
    )


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("root", type=Path)
    print(json.dumps(run(args.parse_args().root), sort_keys=True, indent=2))
