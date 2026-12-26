"""One state-local participation cache over Centene's shared national clinician files."""

import csv
import gzip
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_ky import PIN
from scripts.marketplace_ambetter_ky_directory import INDEX_HASH
from scripts.marketplace_bcbstx import MANIFEST
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


def records(stream):
    require(stream.read(5) == b"[\n {\n", "Invalid array prefix")
    sep = b"\n },\n {\n"
    buf = b""
    while chunk := stream.read(2**21):
        parts = (buf + chunk).split(sep)
        buf = parts.pop()
        if parts:
            batch = json.loads(b"[{" + b"},{".join(parts) + b"}]")
            require(len(batch) == len(parts), "Record boundary")
            yield from batch
        require(len(buf) < 4_000_000, "Oversize row")
    tail = json.loads(b"[{" + buf)
    require(len(tail) == 1, "Unexpected tail")
    yield tail[0]


def eligible(item, signatures):
    if item["type"] != "INDIVIDUAL" or not re.fullmatch(
        r"1[0-9]{9}", item["npi"] or ""
    ):
        return
    if not "2025-12-25" <= item["last_updated_on"] <= "2026-12-25":
        return
    local = {a["state"] for a in item.get("addresses") or [] if a.get("state")}
    plans = {s: set() for s in local}
    for p in item.get("plans") or []:
        key = p.get("plan_id") or ""
        if (
            key[5:7] in plans
            and p["plan_id_type"] == "HIOS-PLAN-ID"
            and p["network_tier"] == "PREFERRED"
            and 2027 in p["years"]
            and re.fullmatch(r"[0-9]{5}[A-Z]{2}[0-9]{7}", key)
        ):
            plans[key[5:7]].add(key)
    groups = {}
    for state, ids in plans.items():
        if not ids:
            continue
        signature = tuple(sorted(ids))
        if signature not in signatures:
            signatures[signature] = hashlib.sha256(
                ",".join(signature).encode()
            ).hexdigest()
        groups[state] = signatures[signature]
    for a in item["addresses"]:
        state = a.get("state")
        if state not in groups:
            continue
        postal = str(a.get("zip") or "")[:5]
        city = " ".join(str(a.get("city") or "").upper().split())
        street = " ".join(str(a.get("address") or "").split())
        if city and street and re.fullmatch("[0-9]{5}", postal):
            yield (
                state,
                item["npi"],
                city,
                postal,
                street,
                a.get("address_2") or "",
                item["last_updated_on"],
                item.get("accepting") or "",
                groups[state],
            )


def run(manifest, prior):
    require(
        hashfile(manifest) == MANIFEST and hashfile(prior) == PIN["directory"],
        "Input drift",
    )
    pinned = json.loads(prior.read_bytes())
    require(
        pinned["index"] == INDEX_HASH and len(pinned["sources"]) == 64, "Missing roster"
    )
    with manifest.open() as f:
        info = {
            r["source"]: r
            for r in csv.DictReader(f)
            if r["source"] in pinned["sources"]
        }
    signatures = {}
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "1000MB",
            "max_temp_directory_size": "0GB",
        }
    ) as d:
        q = d.execute
        q(
            "create temp table addresses(state varchar,npi varchar,city varchar,postal varchar,street varchar,suite varchar,as_of date,accepting varchar,plan_set varchar,shard varchar)"
        )
        for i, (url, sha) in enumerate(sorted(pinned["sources"].items()), 1):
            path = Path(info[url]["path"])
            require(hashfile(path) == sha, "Roster drift")
            with gzip.open(path) as f:
                rows = {
                    row for item in records(f) for row in eligible(item, signatures)
                }
            if rows:
                q(
                    "insert into addresses select "
                    + ",".join(["unnest(?)"] * 9)
                    + ",?",
                    [*map(list, zip(*rows, strict=True)), path.name],
                )
            if i % 8 == 0:
                print(
                    i,
                    len(signatures),
                    q("select count(*) from addresses").fetchone(),
                    flush=True,
                )
        q("create temp table memberships(plan_set varchar,plan_id varchar)")
        q(
            "insert into memberships select unnest(?),unnest(?)",
            list(
                map(
                    list,
                    zip(
                        *[(s, p) for keys, s in signatures.items() for p in keys],
                        strict=True,
                    ),
                )
            ),
        )
        with reservation(450_000_000):
            out = Path(
                tempfile.mkdtemp(
                    prefix="ambetter-directory-",
                    dir=data_directory(ROOT / "reports/national-discovery"),
                )
            )
            print(out, flush=True)
            for name, order in [
                ("addresses", "state,npi,postal,city,plan_set,shard"),
                ("memberships", "plan_set,plan_id"),
            ]:
                q(
                    "copy (from "
                    + name
                    + " order by "
                    + order
                    + ") to ? (compression zstd)",
                    [str(out / (name + ".parquet"))],
                )
            (out / "evidence.json").write_text(
                json.dumps(
                    {
                        "index": INDEX_HASH,
                        "manifest": MANIFEST,
                        "sources": pinned["sources"],
                        "type": "INDIVIDUAL",
                        "year": 2027,
                        "tier": "PREFERRED",
                        "scope": "HIOS-PLAN-ID in address state",
                        "files": {p.name: hashfile(p) for p in out.glob("*.parquet")},
                    },
                    indent=2,
                )
            )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
