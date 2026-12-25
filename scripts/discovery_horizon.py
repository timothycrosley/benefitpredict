"""Resolve Horizon's truncated NJ HIOS values with independent state and federal checks."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
from compression import zstd
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.discovery_ky import digest, require

INDEX = "https://horizonblue.sapphiremrfhub.com/tocs/202612/2026-12-01_horizon-healthcare-services_index.json"
INDEX_SHA = "5ad344b3ca541eabba3c2875c5de372059566630a956bb8b98be99f01a905b93"
NJ = "36de7485cc78790bbc1261c498695054b2793ef66a1f624311cc1baa2aeda6b2"
CMS = "https://www.cms.gov/files/zip/"
URR = {
    2026: (
        "py2026-puf-20260327.zip",
        "9575fccc0ec23044446d806cabde461805f3667799924912d7bdd7b0e0d00093",
    ),
    2027: (
        "urr-puf-2027.zip",
        "4ede85770aad3f85ceb3c1b038a37dc994f4c80e1ec8a27f2425ca304c79ba94",
    ),
}
SBE = {
    2024: "df7dda5999dbb4d2e961b5ff120cbe564e1128f173df81d8f008c0db95b1ac67",
    2025: "4b59aa3c909f47e21eb90e9f3b8baf320652096aae90591c55168c39f389969a",
    2026: "3eee69957082ea6278db0ca933ccbb454c5d3a750644d87f29b70dcb5d0af468",
}
# Stored content hash, compressed length, 16 KiB decompressed prefix hash, compact practice hash.
FILES = {
    "OMT1": (
        "242757855f42f155e7ef57012b580081e287b5d1907ad5d2cd611ee9c659ce3c",
        896056103,
        "844bd63a489083fbc1190d8b2a1ba37c1b61b621c6cfcaab6e1c7995eb96adc7",
        "87c7b77291a13b17bd8f889ee5d733632a6f9c411d982d9848f5c19a89502a39",
    ),
    "OMT2": (
        "b5a761dfd8fcee32b6d41251562c9e048834170c5d4119b5a9aabd5dea9df4b2",
        339856846,
        "be90e0955356d4bf0b5c71623230c53c690a7cd2d02a7178e6cd4e65861d0b54",
        "4523a61a7be197f43bacce85d8ec14d26233bb55e516c0cf408c5ae30e784fb0",
    ),
    "MCEX": (
        "2a20889ca5f1e18fdad631ae8f1a4a62a9fc17bffc8c942e4fd3768761364e18",
        1251311792,
        "3102669c27f46db0284a96947b1aa5d09551b68516f8d68d6839a6379a31eddc",
        "98f668cefda39e5efdb3fca31d41a17f70ecc391b6fbf7f50d9d0c96d66fd73d",
    ),
}


def rows(archive, hint):
    with ZipFile(archive) as z:
        (member,) = [m for m in z.namelist() if hint in m]
        with io.TextIOWrapper(z.open(member), encoding="cp1252") as f:
            yield from csv.DictReader(f)


def resolve(suffix, files):
    require(re.fullmatch(r"1?NJ[0-9]{7}", suffix), "Unexpected truncation")
    choices = [
        {r["PLAN_ID"] for r in rr if r["PLAN_ID"].endswith(suffix)} for rr in files
    ]
    require(
        all(len(c) == 1 for c in choices) and len(set.union(*choices)) == 1,
        "Suffix collision or year drift",
    )
    pid = next(iter(choices[0]))
    require(pid.startswith("91661NJ") and len(pid) == 14, "Wrong issuer")
    return pid


def links(groups, filings):
    records = {}
    for idx, g in enumerate(groups):
        for plan in g["reporting_plans"]:
            if plan["plan_id_type"] != "HIOS":
                continue
            require(
                plan["issuer_name"] == "Horizon BCBSNJ",
                "Affiliate requires separate audit",
            )
            raw = plan["plan_id"]
            pid = resolve(raw, filings.values())
            market = plan["plan_market_type"]
            info = records.setdefault(
                pid,
                {
                    "raw": raw,
                    "title": plan["plan_name"],
                    "market": market,
                    "structures": [],
                },
            )
            require(
                (info["raw"], info["title"], info["market"])
                == (raw, plan["plan_name"], market),
                "Inconsistent identity",
            )
            for year, all_plans in filings.items():
                matches = [r for r in all_plans if r["PLAN_ID"] == pid]
                require(
                    {r["MARKET"] for r in matches}
                    == {{"Group": "Small Group", "Individual": "Individual"}[market]},
                    "Conflicting market",
                )
                info[str(year)] = sorted({r["PLAN_NAME"] for r in matches})
            info["structures"].append(idx)
    return records


def historical(folder, raw, plans, inputs):
    for year, sha in SBE.items():
        name = f"newjerseysbepuf{year}.zip"
        src = raw / name if year == 2026 else folder / f"nj{year}.zip"
        require(digest(src) == sha, "Updated SBE source")
        inputs[CMS + name] = sha
        networks = {
            r["NETWORK ID"]: (r["NETWORK NAME"], r["NETWORK URL"])
            for r in rows(src, "NJNetworks")
            if r["ISSUER ID"] == "91661" and r["MARKET COVERAGE"] == "Individual"
        }
        seen = set()
        for p in rows(src, "NJPlans"):
            pid = p["STANDARD COMPONENT ID"]
            if pid not in plans or p["PLAN ID"] != pid + "-01":
                continue
            net = p["NETWORK ID"]
            label, url = networks[net]
            require(
                not url
                and net == ("NJN003" if pid.startswith("91661NJ234") else "NJN001")
                and pid not in seen,
                "Historical panel changed",
            )
            seen.add(pid)
            plans[pid].setdefault("historical_sbe", {})[str(year)] = {
                "network": net,
                "label": label,
                "name": p["PLAN MARKETING NAME"],
            }
        require(seen == set(plans) - {"91661NJ2340012"}, "SBE mismatch")


def file_checks(root, groups, db):
    result = {}
    for label, (sha, size, prefix, compact_sha) in FILES.items():
        urls = {
            f["location"]
            for g in groups
            for f in g["in_network_files"]
            if "/2026-11-24_Horizon-BCBSNJ_" in f["location"]
            and f["location"].endswith("_" + label + "_in-network-rates_1_of_1.json.gz")
        }
        (url,) = urls
        refs = [
            i
            for i, g in enumerate(groups)
            if any(f["location"] == url for f in g["in_network_files"])
        ]
        path = root / "archive/blobs" / sha[:2] / (sha + ".gz")
        require(path.stat().st_size == size, "Archive length")
        with gzip.open(path, "rb") as f:
            head = f.read(16384)
        require(hashlib.sha256(head).hexdigest() == prefix, "Changed header")
        header = json.loads(
            head.split(b'"provider_references"')[0].rstrip().rstrip(b",") + b"}"
        )
        require(header["plan_id_type"] == "hios", "Header HIOS absent")
        (panel,) = {
            x.decode() for x in re.findall(rb'"network_name":\s*\["([^"]+)', head)
        }
        require(panel.endswith("-" + label), "Wrong first network")
        compact = (
            root / "compact/national-practices-20261220-both/NJ" / (sha + ".parquet")
        )
        require(digest(compact) == compact_sha, "Changed compact source")
        clues = db.execute(
            """select code,count(distinct county),count(distinct org)
            from read_parquet(?) where basis='negotiated' and modifier='' and code in ('99203','99213','93000')
            group by code order by code""",
            [str(compact)],
        ).fetchall()
        result[label] = {
            "url": url,
            "structures": refs,
            "inventory_sha256": sha,
            "bytes": size,
            "sha256_prefix_16384": prefix,
            "header": header,
            "sample_network": panel,
            "compact_sha256": compact_sha,
            "compact_leads": {
                c: {"counties": n, "organizations": m} for c, n, m in clues
            },
        }
    return result


def audit(root, folder, identity):
    require(digest(identity) == NJ, "Updated state alias map")
    src = root / "archive/blobs" / INDEX_SHA[:2] / (INDEX_SHA + ".json.zst")
    index = zstd.decompress(src.read_bytes())
    require(hashlib.sha256(index).hexdigest() == INDEX_SHA, "Updated index")
    groups = json.loads(index)["reporting_structure"]
    raw = root / "raw/parity20"
    inputs = {INDEX: INDEX_SHA}
    filings = {}
    for year, (url, sha) in URR.items():
        path = raw / f"urr{year}.zip"
        require(digest(path) == sha, "Updated URR")
        inputs[CMS + url] = sha
        filings[year] = [r for r in rows(path, "WKSH2") if r["STATE"] == "NJ"]
    proof = links(groups, filings)
    require(
        len(proof) == 35 and sum(len(p["structures"]) for p in proof.values()) == 47,
        "Changed suffix set",
    )
    records = json.loads(identity.read_bytes())["plans"]
    plans = {
        pid: {k: p[k] for k in ("name", "local_id", "county", "filing")}
        for pid, p in records.items()
        if p["issuer"] == "91661"
    }
    historical(folder, raw, plans, inputs)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "96MB", "temp_directory": ""}
    ) as db:
        files = file_checks(root, groups, db)
    for pid, plan in plans.items():
        plan["other_2027_same_title"] = sorted(
            {
                r["PLAN_ID"]
                for r in filings[2027]
                if r["PLAN_NAME"] == plan["name"] and r["PLAN_ID"] != pid
            }
        )
        if pid not in proof:
            require(pid == "91661NJ2340012", "Missing unexpected plan")
            plan["status"] = "absent_from_tic"
            continue
        p = proof[pid]
        require(
            p["market"] == "Individual" and p["2027"] == [plan["name"]],
            "Different plan",
        )
        plan["status"] = (
            "exact_name"
            if p["title"] == plan["name"]
            else "historical_name_only"
            if any(r["name"] == p["title"] for r in plan["historical_sbe"].values())
            else "title_conflict"
        )
        plan["files"] = sorted(
            label
            for label, details in files.items()
            if set(details["structures"]) & set(p["structures"])
        )
        require(
            plan["files"]
            == (["OMT1", "OMT2"] if pid.startswith("91661NJ234") else ["MCEX"]),
            "Unexpected routing",
        )
    return {
        "inputs": inputs,
        "identity_sha256": NJ,
        "year": 2027,
        "issuer": "91661",
        "state": "NJ",
        "all_hios_suffixes": proof,
        "plans": plans,
        "files": files,
        "tier_status": "keep OMT1 and OMT2 separate",
        "directory_2027_verified": False,
        "new_prices": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "folder", "identity"):
        parser.add_argument(name, type=Path)
    print(json.dumps(audit(**vars(parser.parse_args())), sort_keys=True, indent=2))
