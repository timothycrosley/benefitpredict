"""Screen retained Excellus index schedules with exact provider network filters."""

import argparse
import csv
import gzip
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

import ijson

from benefitpredict.warehouse import find_ingest_binary, run_rust_ingest
from scripts.broad_roster import RULES, WORK
from scripts.marketplace_breadth import READER
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

DAY = "2026-12-01"
INDEX = "7a5990392a8f81677492921658e1021d32c1e1ce008330b609d3bfa39605c4a3"


def provider_keys(stream, network):
    # Only read references before the much larger price array.
    groups = {}
    for prefix, event, value in ijson.parse(stream):
        if (prefix, event) == ("in_network", "start_array"):
            require(groups, "Missing provider references")
            return sorted(k for k, v in groups.items() if v)
        if prefix == "provider_references.item" and event == "start_map":
            group = None
            names = []
        if prefix == "provider_references.item.provider_group_id" and event in (
            "number",
            "string",
        ):
            group = int(value)
        if prefix == "provider_references.item.network_name.item" and event == "string":
            names.append(value)
        if prefix == "provider_references.item" and event == "end_map":
            require(
                group is not None and names and group not in groups,
                "Ambiguous network reference",
            )
            groups[group] = network in names
    raise ValueError("Missing network array")


def prepare(cache, ny, root):
    import national_excellus_rates as exc

    idx = cache / f"{DAY}_Excellus-BlueCross-BlueShield_index.json.gz"
    require(hashfile(idx) == INDEX, "Review changed index")
    with gzip.open(idx) as f:
        links = exc.schedules(json.load(f), DAY)
    schedules = exc.eligible(Path("site/us"), links)
    records = {p["plan_id"]: p for p in json.loads((ny / "plans.json").read_bytes())}
    for rows in schedules.values():
        for ids in rows.values():
            for pid in ids:
                r = records[pid]
                require(
                    not r["child_only"]
                    and (r["pnds"], r["indicator"], r["company_network"])
                    == ("0038", 1, "NYN005"),
                    "Conflicting DFS network " + pid,
                )
    with open("build/pricecheck19/sources.csv") as f:
        sources = {r["source_without_query"]: r["sha256"] for r in csv.DictReader(f)}
    key = hashlib.sha256(
        (INDEX + hashfile(find_ingest_binary()) + exc.HEADER).encode()
    ).hexdigest()
    target = data_directory(root / "normalized/national-coverage/excellus" / key)
    jobs = []
    manifest = {}
    for url in sorted(set().union(*schedules)):
        digest = sources[url]
        source = cache / Path(url).name
        require(hashfile(source) == digest, "Changed Excellus file")
        with ZipFile(source) as z:
            require(z.namelist() == [source.stem], "Unexpected ZIP member")
            with z.open(source.stem) as f:
                groups = provider_keys(f, exc.HEADER)
        manifest[url] = {"digest": digest, "exchange_group_ids": groups}
        if not groups:
            continue
        part = target / digest
        if not part.exists():
            with tempfile.TemporaryDirectory(dir=target) as work:
                stage = Path(work) / "part"
                meta = run_rust_ingest(
                    source, stage, expected_network=exc.HEADER, filter_network=True
                )
                require(
                    meta["reporting_entity_name"] in (exc.ENTITY, "Univera Healthcare"),
                    "Unexpected entity",
                )
                exc.publication(meta["last_updated_on"], DAY)
                (stage / "hashes.json").write_text(
                    json.dumps({p.name: hashfile(p) for p in stage.iterdir()})
                )
                stage.rename(part)
        for name, sha in json.loads((part / "hashes.json").read_bytes()).items():
            require(hashfile(part / name) == sha, "Cache drift")
        meta = json.loads((part / "meta.json").read_bytes())
        manifest[url]["updated"] = meta["last_updated_on"]
        counties = sorted(
            {
                county
                for urls, rows in schedules.items()
                if url in urls
                for county in rows
            }
        )
        jobs.append(
            [
                digest,
                meta["rate_rows"],
                {"NY": [False, counties]},
                meta["provider_rows"],
                meta["rate_provider_rows"],
            ]
        )
    require(len({job[0] for job in jobs}) == len(jobs), "Duplicate active content")
    routes = [
        {
            "files": sorted(
                sources[u] for u in urls if manifest[u]["exchange_group_ids"]
            ),
            "counties": {f: sorted(ids) for f, ids in sorted(rows.items())},
        }
        for urls, rows in schedules.items()
    ]
    return target, jobs, manifest, routes


def run(cache, ny, root):
    target, jobs, manifest, routes = prepare(cache, ny, root)
    require(hashfile(WORK / "rules.json") == RULES, "Billing rules")
    identity = {
        "normalized": target.name,
        "reader": hashfile(READER),
        "rules": RULES,
        "registry": hashfile(WORK / "registry.parquet"),
        "index": INDEX,
        "routes": routes,
        "jobs": jobs,
        "sources": manifest,
    }
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    folder = data_directory(root / "compact/national-coverage/excellus" / key)
    for name in ("rules.json", "registry.parquet"):
        link = folder / name
        if not link.exists():
            link.symlink_to(WORK / name)
        require(link.resolve() == WORK / name, "Unexpected input")
    for name, data in (("identity.json", identity), ("jobs.json", jobs)):
        path = folder / name
        if path.exists():
            require(json.loads(path.read_bytes()) == data, "Review input change")
        else:
            path.write_text(json.dumps(data))
    data_directory(folder / "prices")
    print(folder, len(jobs), flush=True)
    subprocess.run([READER, target, folder, "4"], check=True)
    print(sum(int((folder / "prices" / j[0] / "count").read_text()) for j in jobs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("ny", type=Path)
    args = parser.parse_args()
    with reservation(30_000_000_000) as root:
        run(args.cache, args.ny, root)
