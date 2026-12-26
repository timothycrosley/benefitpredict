"""Project just the named five-state gaps from cached Centene group directories."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import sqlite3
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from scripts.discovery_ga import CMS, PINS
from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT, data_directory, reservation

FOLDERS = {
    "MS": (
        "90714",
        "ambetter-ms-jgxmjzyh",
        "5c879de21c2643510ec6c06020234456b05aea124ffbdb15ff8c38a9f3649c24",
    ),
    "MO": (
        "99723",
        "ambetter-mo-vhzjlip8",
        "c6202b6f575f16e9266a92cb44f79afc60383f2b28aba33325600da0546a1c0b",
    ),
    "TN": (
        "70111",
        "ambetter-tn-fncy3jnf",
        "3fac2c5b438ca07a1578d4534fe816de8b40b8d2dc22a4e39c25449f411b7005",
    ),
    "KS": (
        "34368",
        "ambetter-ks-wj1uomev",
        "503cadf777a7bee0c8c789d2431ffc19da403423df56a2045a9e4a73fc3dc744",
    ),
    "IN": (
        "35065",
        "ambetter-in-izufu8br",
        "273d519c81b4c3aeadafa41fd0df03662d4d44a10217abcac5b052602ebb2dd6",
    ),
}
ZIP_SHA = "3ed41278d637dc249e0323306f68be8a6c234e3090f4de88ef328dee71aeaaaf"
DEST = ROOT / "reports/national-discovery"
CACHE = Path.home() / ".cache/benefitpredict/national-20261212/networks"
BOUNDARY = b"\n },\n {"


def gaps():
    db = sqlite3.connect(f"file:{DEST}/inventory.sqlite?mode=ro&immutable=1", uri=True)
    result = {}
    try:
        for state, (issuer, _, _) in FOLDERS.items():
            rows = db.execute(
                "select plan,county from current_basket where state=? and issuer=? and current_services=0 order by 1,2",
                [state, issuer],
            ).fetchall()
            plans = sorted({p for p, c in rows})
            counties = sorted({c for p, c in rows})
            require(
                rows == [(p, c) for p in plans for c in counties]
                and all(p.startswith(issuer + state) for p in plans),
                "Review nonuniform scope",
            )
            result[state] = {"plans": plans, "counties": counties}
    finally:
        db.close()
    require(
        sum(len(d["plans"]) * len(d["counties"]) for d in result.values()) == 2718,
        "Baseline moved",
    )
    return result


def zipareas():
    result = defaultdict(set)
    z = ROOT / "raw/parity20/zipcounty"
    require(digest(z) == ZIP_SHA, "ZIP map changed")
    with z.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f, delimiter="|"):
            if code := r["GEOID_ZCTA5_20"]:
                result[code].add(r["GEOID_COUNTY_20"])
    return result


def objects(stream):
    require(stream.read(4) == b"[\n {", "Changed opening")
    tail = b""
    while buf := stream.read(500000):
        *parts, tail = (tail + buf).split(BOUNDARY)
        require(len(tail) < 8_000_000, "Unexpected item length")
        for x in parts:
            yield b"{" + x + b"}"
    require(tail.rstrip().endswith(b"}\n]"), "Changed closing")
    yield b"{" + tail.rstrip()[:-1].rstrip()


def target(record, scope, zipmap):
    for address in record["addresses"]:
        st = address.get("state")
        if st not in scope:
            continue
        postal = str(address.get("zip") or "")[:5]
        regions = zipmap.get(postal, set())
        possible = regions.intersection(scope[st]["counties"])
        if not possible:
            continue
        ids = sorted(
            {
                p["plan_id"]
                for p in record["plans"]
                if p["plan_id"] in scope[st]["plans"]
                and p["plan_id_type"] == "HIOS-PLAN-ID"
                and 2027 in p["years"]
                and p["network_tier"] == "PREFERRED"
            }
        )
        if not ids:
            continue
        yield {
            "state": st,
            "postal": postal,
            "city": address.get("city"),
            "street": address.get("address"),
            "suite": address.get("address_2"),
            "npi": record.get("npi"),
            "business": record.get("group_name") or record.get("facility_name"),
            "kind": record.get("type"),
            "roles": record.get("facility_type"),
            "as_of": record.get("last_updated_on"),
            "year": 2027,
            "tier": "PREFERRED",
            "plans": ids,
            "county_leads": sorted(possible),
            "zcta_counties": sorted(regions),
        }


def run(index, manifest):
    require(digest(index) == PINS["index.json"], "Index changed")
    urls = sorted(
        u
        for u in json.loads(index.read_bytes())["provider_urls"]
        if "/provider_facility_" in u
    )
    with manifest.open() as f:
        sources = {
            r["source"]: r
            for r in csv.DictReader(f)
            if r["source"] in urls and r["check"] == "ok"
        }
    require(len(sources) == len(urls) == 64, "Not full directory")
    scope = gaps()
    stats = Counter()
    markers = [(v[0] + k).encode() for k, v in FOLDERS.items()]
    zipmap = zipareas()
    details = []
    data = io.BytesIO()
    with gzip.GzipFile(fileobj=data, mode="wb", compresslevel=3, mtime=0) as out:
        for part, url in enumerate(urls):
            file = CACHE / (url.rsplit("/", 1)[-1] + ".gz")
            require(
                str(file) == sources[url]["path"]
                and file.stat().st_size == int(sources[url]["bytes"]) < 9000000,
                "Cached shard",
            )
            b = file.read_bytes()
            sha = hashlib.sha256(b).hexdigest()
            with gzip.GzipFile(fileobj=io.BytesIO(b)) as f:
                for number, rec in enumerate(objects(f), 1):
                    if not any(m in rec for m in markers):
                        continue
                    for row in target(json.loads(rec), scope, zipmap):
                        stats[row["state"] + " " + str(row["kind"])] += 1
                        row.update(part=part, row=number)
                        out.write(
                            json.dumps(row, separators=(",", ":")).encode() + b"\n"
                        )
                details.append(
                    {
                        "url": url,
                        "sha256": sha,
                        "rows": number,
                        "bytes": len(b),
                        "expanded": f.tell(),
                    }
                )
            require(data.tell() < 30_000_000, "Size limit")
            if (part + 1) % 16 == 0:
                print(part + 1, stats, flush=True)
    body = data.getvalue()
    proof = {
        "checked": "2026-12-25",
        "index_url": CMS,
        "index_sha256": PINS["index.json"],
        "manifest": digest(manifest),
        "subset_sha256": hashlib.sha256(body).hexdigest(),
        "cached_sources": details,
        "targets": scope,
        "rows": stats,
        "zipcounty": ZIP_SHA,
        "scope": "Positive preferred 2027 HIOS memberships only. GROUP and FACILITY separately. ZCTA intersections are leads only. No site, price or participating clinician assertion.",
    }
    with reservation(len(body) + 500000) as root:
        dest = Path(
            tempfile.mkdtemp(
                prefix="centene-gaps-",
                dir=data_directory(root / "reports/national-coordination/discovery"),
            )
        )
        (dest / "sites.jsonl.gz").write_bytes(body)
        (dest / "manifest.json").write_text(
            json.dumps(proof, indent=2, sort_keys=True) + "\n"
        )
        print(dest, digest(dest / "manifest.json"), len(body))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("index", type=Path)
    cli.add_argument("manifest", type=Path)
    args = cli.parse_args()
    run(args.index, args.manifest)
