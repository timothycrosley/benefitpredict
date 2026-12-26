"""Private raw replay of lost UHC admission routes, independent of provider and amount filters."""

import csv
import gzip
import json
import tempfile
import time
from collections import Counter
from pathlib import Path

import ijson

from scripts.marketplace_admissions import admission_key
from scripts.marketplace_setting import inputs
from scripts.marketplace_workers import admissions
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

OUT = ROOT / "reports/national-coordination/integration"
LOSS = OUT / "filter-review-s3hu3ngr/county-changes.csv"
PINS = (
    "a94108fd7e49ade7c90ff037ba84f5f052f24befb52c29f76485267f78f5e6df",
    "11db859a242f65a14f9a8066f59c414ae9b953d0b597d2ee44f37a4cbc648a4c",
)
CODES = {"MS-DRG-788", "MS-DRG-807"}


def losses():
    require(hashfile(LOSS) == PINS[0], "Loss ledger drift")
    with LOSS.open() as f:
        rows = [r for r in csv.DictReader(f) if r["reason"] == "exgn_held"]
    require(
        len(rows) == len({(r["county"], r["plan"]) for r in rows}) == 5517,
        "Unexpected scope",
    )
    return rows


def extract(path, record):
    sha = record["digest"]
    require(hashfile(path) == sha, "Raw disclosure drift")
    groups = {}
    with gzip.open(path) as stream:
        for index, g in enumerate(ijson.items(stream, "provider_references.item")):
            gid = g["provider_group_id"]
            require(type(gid) is int and gid not in groups, "Invalid provider group")
            groups[gid] = [index, g]
    require(groups, "No group table")
    rows = []
    counts = Counter()
    with gzip.open(path) as stream:
        for i, item in enumerate(ijson.items(stream, "in_network.item")):
            code = admission_key(
                item.get("billing_code_type"), item.get("billing_code", "")
            )
            if code and len(item["billing_code"]) == 3:
                counts["unpadded"] += 1
            if code not in CODES:
                continue
            counts[code] += 1
            for j, r in enumerate(item["negotiated_rates"]):
                refs = r.get("provider_references", [])
                require(
                    all(type(g) is int and g in groups for g in refs),
                    "Unresolved group",
                )
                rows.append(
                    {
                        "item": i,
                        "rate": j,
                        "code": code,
                        "context": {
                            k: v
                            for k, v in item.items()
                            if k not in ("negotiated_rates", "name", "description")
                        },
                        "terms": r,
                    }
                )
    return {
        "state": record["state"],
        "sha": sha,
        "source": record["source"],
        "network": record["network"],
        "file": str(path),
        "groups": groups,
        "rows": rows,
        "counts": counts,
    }


def run():
    wanted = Counter(r["state"] for r in losses())
    items = list(admissions())
    require(
        items and hashfile(items[0]["folder"].parent / "inventory.json") == PINS[1],
        "Inventory drift",
    )
    paths = {sha: p for sha, url, p in inputs()}
    work = [r for r in items if r["state"] in wanted]
    require(
        len(work) == len(wanted) == len({r["state"] for r in work}), "State mapping"
    )
    with reservation(500_000_000):
        out = Path(
            tempfile.mkdtemp(prefix="admission-originals-", dir=data_directory(OUT))
        )
    print(out, flush=True)
    start = time.monotonic()
    for r in sorted(work, key=lambda i: paths[i["digest"]].stat().st_size):
        state = r["state"]
        with reservation(500_000_000):
            p = out / (state + ".json.gz")
            try:
                result = extract(paths[r["digest"]], r)
                with gzip.open(p, "xt", compresslevel=2) as f:
                    json.dump(result, f, default=str)
                receipt = {
                    "file": hashfile(p),
                    "groups": len(result["groups"]),
                    "counts": result["counts"],
                    "blocks": len(result["rows"]),
                    "sha": r["digest"],
                }
                del result
            except (OSError, ValueError, KeyError, ijson.JSONError) as exc:
                receipt = {"failure": str(exc)}
            (out / (state + ".receipt.json")).write_text(json.dumps(receipt))
            print(
                state,
                round(time.monotonic() - start, 1),
                receipt.get("counts", receipt),
                flush=True,
            )


if __name__ == "__main__":
    run()
