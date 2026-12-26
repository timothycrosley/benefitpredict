"""Audit Sanford's 2027 plan networks and December 2026 TiC prefixes offline."""

import argparse
import csv
import hashlib
import json
import re
import struct
import subprocess
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import ijson

from scripts.discovery_ky import digest, require

MANUAL = "https://www.sanfordhealthplan.com/-/media/files/documents/providers/forms/399-630-665-booklet-downloadable-version-shp-provider-manual-8_5x11.pdf"
SITE = "https://tools.sanfordhealthplan.com/json/"
BASE = "https://downloads.sanfordhealthplan.com/2026-12-20_SHP-SANFORD-HEALTH-PLAN"
FILES = {
    "manual.pdf": (
        MANUAL,
        "eff506966b23f2655bd4e103158efc2e78aef419d97c238cef6c1f9ad33fdbdd",
    ),
    "dec.zip": (
        BASE + "_index.json.zip",
        "2b13a4a2d2dea31029ca49436fa2a6c9d6747ed2f25d4b0d647323de588192f0",
    ),
    "cms.json": (
        SITE + "index.json",
        "2f2b843406e060125f595b79859eaba4172a870bf0a67b7295a9bf5f05331721",
    ),
}
PLAN = "plan-8fe88b233a08a5ee"
PROVIDER = "clinicians-5a7aef7887673d47"
PLAN_SHA = "331a70b39d4f3a08b40aa367704e54b77636284647dc00fecf207aeedc70cf25"
PROVIDER_SHA = "82d6a70ea5183072a1722974f697ad7bacf0d0bfdd1ae1fd37052f90b3a2a3ad"
FILING_SHA = "8d58d347019b129de892cbd360e643a6ca5ca40cf37c567d3b15afd53d6bd6a3"
PREFIX = {
    4: ("1cf587084431d5349b52e06e88f0b458c677ed49609824ac14dc4cc273af6926", 69450728),
    5: ("e062ccb0358ac4f7dac54ad7a444e1666add3a5df66f0a509f0b9f5ea35daa08", 67987944),
    6: ("121c05e25deaedc6b0f26c3bb1feae3c2f7a0ef832ddea6444a37e0f0652bc8b", 67974647),
}
NETWORK = {"SIMPLICITY": "SANFORD BROAD NETWORK", "SHPTRUE": "SANFORD FOCUSED NETWORK"}


def plan_tiers(rows, requested):
    result = {}
    for r in rows:
        pid = r["plan_id"]
        if pid not in requested or 2027 not in r["years"]:
            continue
        (tier,) = r["network"]
        key = tier["network_tier"]
        title = {"SHPTRUE": "TRUE", "SIMPLICITY": "Simplicity"}[key]
        require(
            r["plan_id_type"] == "HIOS-PLAN-ID"
            and pid not in result
            and r["marketing_name"].startswith("Sanford Individual " + title + " "),
            "Plan mismatch",
        )
        result[pid] = key
    require(result.keys() == requested, "Missing filed plan")
    return result


def index_files(rows):
    """Only individual rows with in-network files, keyed by URL, never array order."""
    result = {}
    for r in rows:
        plans = [
            p for p in r["reporting_plans"] if p["plan_market_type"] == "individual"
        ]
        if not plans or not r.get("in_network_files"):
            continue
        (url,) = [i["location"] for i in r["in_network_files"]]
        ids = {p["plan_id"] for p in plans}
        require(
            url not in result
            and len(ids) == len(plans)
            and all(
                p["plan_id_type"] == "HIOS"
                and re.fullmatch(r"[0-9]{3,5}", p["plan_id"])
                for p in plans
            ),
            "Re-review internal identifiers",
        )
        result[url] = sorted(ids)
    return result


def prefix_rows(blob, url):
    """Process only complete provider references from a pinned deflated prefix."""
    require(blob[:4] == b"PK\x03\x04" and blob[8:10] == b"\x08\x00", "Wrong zip format")
    n, e = struct.unpack_from("<HH", blob, 26)
    require(
        blob[30 : 30 + n].decode() == url.rsplit("/", 1)[1].removesuffix(".zip"),
        "Wrong member",
    )
    inflated = zlib.decompressobj(-15).decompress(blob[30 + n + e :], 10_000_000)
    header, groups = inflated.decode().split('"provider_references": [', 1)
    fields = json.loads(header.rstrip().removesuffix(",") + "}")
    require(
        fields["version"] == "2.0.1"
        and fields["last_updated_on"] == "2026-12-16"
        and fields["reporting_entity_name"] == "Sanford Health Plan",
        "Changed disclosure",
    )
    # The prefix covers a partial final object. Never interpret its provider data.
    decoder = json.JSONDecoder()
    offset = 0
    for _ in range(groups.count('"network_name":')):
        row, offset = decoder.raw_decode(groups, offset)
        require(groups[offset] == ",", "Unexpected end of group")
        offset += 1
        yield row
    require(
        groups[offset:].startswith('{\n\t\t"provider_group_id":'),
        "Unexpected prefix boundary",
    )


def groups_by_tier(rows):
    """Group IDs are scoped to one URL. Preserve all names on shared groups."""
    selected = {}
    npis = defaultdict(set)
    seen = set()
    for row in rows:
        group = row["provider_group_id"]
        require(group not in seen, "Duplicate group")
        seen.add(group)
        names = row["network_name"]
        for tier, name in NETWORK.items():
            if name in names:
                selected[group] = names
                npis[tier].update(
                    n for g in row["provider_groups"] for n in g["npi"] if n > 0
                )
    return {"complete_references": len(seen), "network_names_by_group": selected}, npis


def directory_masks(rows, tiers):
    """Union repeated NPI records and track exact plan membership via bit masks."""
    masks = {pid: 1 << i for i, pid in enumerate(sorted(tiers))}
    by_npi = {}
    conflicts = Counter()
    for row in rows:
        bits = 0
        for plan in row.get("plans", []):
            pid = plan["plan_id"]
            if pid not in tiers or 2027 not in plan["years"]:
                continue
            if (
                plan["plan_id_type"] != "HIOS-PLAN-ID"
                or plan["network_tier"] != tiers[pid]
            ):
                conflicts[pid] += 1
                continue
            bits |= masks[pid]
        npi = str(row.get("npi", ""))
        if bits and re.fullmatch("[0-9]{10}", npi) and int(npi):
            by_npi[int(npi)] = by_npi.get(int(npi), 0) | bits
    return by_npi, masks, dict(conflicts)


def clinician_directory(path, tiers):
    """Compute the digest and membership in one pass through the local directory."""
    sha = hashlib.sha256()

    class Reader:
        def read(self, n):
            chunk = f.read(n)
            sha.update(chunk)
            return chunk

    with path.open("rb") as f:
        result = directory_masks(ijson.items(Reader(), "item"), tiers)
    require(sha.hexdigest() == PROVIDER_SHA, "Wrong provider source")
    return result


def review(work, parity, filings):
    for name, (_, sha) in FILES.items():
        require(digest(work / name) == sha, name + " digest")
    require(
        digest(filings) == FILING_SHA and digest(parity / PLAN) == PLAN_SHA,
        "Changed filed or directory plans",
    )
    guide = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "10", "-l", "10", work / "manual.pdf", "-"],
        text=True,
    )
    require(
        re.search(r"^Broad\s+.*Signature and Simplicity", guide, re.MULTILINE)
        and re.search(r"^Focused\s+.*Sanford True", guide, re.MULTILINE),
        "Product mapping changed",
    )
    with filings.open() as f:
        ids = {
            r["hios_id"]
            for r in csv.DictReader(f)
            if r["year"] == "2027" and r["hios_id"].startswith(("31195SD", "89364ND"))
        }
    tiers = plan_tiers(json.loads((parity / PLAN).read_text()), ids)
    require(len(tiers) == 32, "Changed filing scope")
    with ZipFile(work / "dec.zip") as z:
        (member,) = z.namelist()
        files = index_files(json.loads(z.read(member))["reporting_structure"])
    require(len(files) == 3, "Changed index scope")
    report = {
        "status": "hold_no_internal_id_to_hios_crosswalk",
        "confirmed_price_associations": 0,
        "year": 2027,
        "network_name_by_tier": NETWORK,
        "sources": FILES
        | {
            PLAN: (SITE + "plans.json", PLAN_SHA),
            PROVIDER: (SITE + "providers.json", PROVIDER_SHA),
            "filings-2027.csv": (None, FILING_SHA),
        },
        "files": {},
    }
    samples = {}
    for i, (sha, size) in PREFIX.items():
        url = f"{BASE}-{i}_in-network-rates.json.zip"
        part = work / f"file{i}.part"
        require(digest(part) == sha, "Wrong prefix")
        group_rows, npis = groups_by_tier(prefix_rows(part.read_bytes(), url))
        samples[url] = npis
        report["files"][url] = {
            **group_rows,
            "prefix_sha256": sha,
            "prefix_bytes": part.stat().st_size,
            "archive_bytes": size,
            "individual_internal_ids": files[url],
            "distinct_npis": {tier: len(ns) for tier, ns in npis.items()},
        }
    directory, masks, conflicts = clinician_directory(parity / PROVIDER, tiers)
    report["directory_conflicts"] = conflicts
    report["plans"] = {
        pid: {
            "tier": tiers[pid],
            "directory_npis": sum(bool(bits & mask) for bits in directory.values()),
            "distinct_prefix_npis_in_same_plan_directory": {
                url: sum(bool(directory.get(n, 0) & mask) for n in group[tiers[pid]])
                for url, group in samples.items()
            },
        }
        for pid, mask in masks.items()
    }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("parity", type=Path)
    parser.add_argument("filings", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            review(args.work, args.parity, args.filings), sort_keys=True, indent=2
        )
    )
