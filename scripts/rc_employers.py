"""Build a local-only sponsor index against the verified WA provider snapshot."""

import argparse
import gzip
import hashlib
import json
import re
import subprocess
from collections import defaultdict
from urllib.parse import parse_qs, urlsplit

from scripts.rc_providers import BASE, HF, WEB, check, connect, obj
from scripts.rc_sources import REVS, fetch

OUT = BASE.parent / "employers"
RAW = "bbbba01f1b7dac5ec2b150936a947bec5709fed1"
MANIFESTS = {
    "aetna": (
        "entries/2026-10-21/aetna.jsonl.gz",
        "b4db175ff59b5247c15e1bb2e3707e94587e570cda74db17f8fc7e1e6c95d053",
    ),
    "index": (
        "manifests/2026-10-21/cigna/2026-10-01_cigna-health-life-insurance-company_index.json.gz",
        "212b55f408e19895dc0efa61d37f9f5c35451be43607b6538455c3bb18fd016c",
    ),
}
EXCLUDE = re.compile(
    r"dental|vision|orthodont|pharmacy|medicare|medicaid|exchange", re.IGNORECASE
)


def inputs(download):
    for name, (key, digest) in MANIFESTS.items():
        file = OUT / f"{name}.gz"
        if download and not file.exists():
            url = f"https://huggingface.co/datasets/ratecommons/raw-manifests/resolve/{RAW}/{key}"
            subprocess.run(
                ["curl", "-fsSL", "--retry", "3", url, "-o", file], check=True
            )
        if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError(file)
    for payer, rev in REVS.items():
        folder = BASE / payer
        meta = json.loads((folder / "manifest.json").read_text())
        if meta["sha"] != rev:
            raise ValueError(payer)
        blobs = {x["rfilename"]: x for x in meta["siblings"]}
        for key in (
            "release=2026-10/network.parquet",
            "release=2026-10/source_file.parquet",
            "serving/network_real.parquet"
            if payer in ("aetna", "uhc", "bcbs")
            else "serving/network.parquet",
        ):
            file = folder / ("match-" + key.replace("/", "-"))
            blob = blobs[key]
            digest = blob["lfs"]["sha256"]
            if download:
                fetch((file, key, blob["size"], digest))
            if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
                raise ValueError(file)


def location(url):
    parsed = urlsplit(url)
    if parsed.hostname == "d25kgz5rikkq4n.cloudfront.net" and set(
        parse_qs(parsed.query, keep_blank_values=True)
    ) <= {"Expires", "Signature", "Key-Pair-Id"}:
        return parsed._replace(query="").geturl()
    return url


def employer_id(value):
    value = re.sub(r"[- ]", "", value or "")
    return value if re.fullmatch("[0-9]{9}", value) and len(set(value)) > 1 else ""


def links(db, payer):
    folder = BASE / payer
    name = "network_real" if payer in ("aetna", "bcbs", "uhc") else "network"
    rows = db.execute(f"""select w.net,w.source_id,w.source_file,n.file_names,n.plan_names,s.name,s.url,s.header
        from '{HF / payer}/networks.parquet' w
        join '{folder}/match-serving-{name}.parquet' n on hex(n.network_id)=w.source_id
        join '{folder}/match-release=2026-10-network.parquet' r on r.network_id=n.network_id
        join '{folder}/match-release=2026-10-source_file.parquet' s on s.network_id=n.network_id
        where w.source_file=n.file_names[1] and list_contains(n.file_names,s.name)""").fetchall()
    web = json.loads(gzip.decompress((WEB / payer / "networks.json.gz").read_bytes()))
    verified = {(net, source, file) for net, source, file, *_ in rows}
    if len(verified) != len(web) or verified != {
        (net, source, file) for net, source, _, file in web
    }:
        raise ValueError(f"{payer} network mismatch")
    # Every selectable file must be used by a real price, not merely present in the directory.
    mask = 0
    for (value,) in db.execute(f"""select mask from '{HF / payer}/routes.parquet'
          semi join '{HF / payer}/prices.parquet' using(route)""").fetchall():
        mask |= int(value, 16)
    if mask != sum(1 << net for net, *_ in web):
        raise ValueError(f"{payer} unmatched network bit")
    files = defaultdict(set)
    names = {}
    headers = []
    for net, source, file, parts, plans, part, url, header in rows:
        files[location(url)].add(source)
        names[source] = set(plans or [])
        if len(parts) == 1:
            headers.append((source, json.loads(header or "{}")))
    return {k: next(iter(v)) for k, v in files.items() if len(v) == 1}, names, headers


def aetna_records(files, names):
    # Match the sponsor TOC and the actual in-network manifest by brand,
    # group identifier and complete disclosed name. Never join by EIN alone.
    def entries(kind):
        with gzip.open(OUT / "aetna.gz") as stream:
            for line in stream:
                entry = json.loads(line)
                if entry["kind"] != kind:
                    continue
                for plan in entry.get("plans") or []:
                    if (
                        plan.get("planMarketType") == "group"
                        and plan.get("planIdType") == "ein"
                    ):
                        yield (
                            entry,
                            (
                                entry["brand"],
                                employer_id(plan["planId"]),
                                plan["planName"],
                            ),
                        )

    toc = defaultdict(set)
    for entry, key in entries("toc"):
        toc[key].add(entry["name"])
    routes = defaultdict(set)
    for entry, key in entries("in_network"):
        source = files.get(entry["url"])
        if source and key[2] in names[source] and len(toc[key]) == 1:
            routes[key].add(source)
    for key, sources in routes.items():
        _, ein, label = key
        filename = next(iter(toc[key]))
        sponsor = (
            re.sub(r"^\d{4}-\d\d-\d\d_\d+-", "", filename)
            .split("_index.")[0]
            .replace("-", " ")
        )
        if not sponsor or sponsor.startswith("2026"):
            continue
        yield sponsor, label, ein, sources


def records(payer, files, names, headers):
    if payer == "aetna":
        yield from aetna_records(files, names)
        return
    if payer == "cigna":
        with gzip.open(OUT / "index.gz") as stream:
            structures = json.load(stream)["reporting_structure"]
        for item in structures:
            sources = {
                files[location(f["location"])]
                for f in item.get("in_network_files", [])
                if location(f["location"]) in files
            }
            for plan in item["reporting_plans"]:
                yield from group_record(plan, sources)
        return
    for source, plan in headers:
        yield from group_record(plan, {source})


def group_record(plan, sources):
    if (
        plan.get("plan_market_type") == "group"
        and (plan.get("plan_id_type") or "").lower() == "ein"
    ):
        yield (
            plan.get("plan_sponsor_name"),
            plan.get("plan_name"),
            employer_id(plan.get("plan_id")),
            sources,
        )


def main(download=False):
    check()
    OUT.mkdir(exist_ok=True)
    inputs(download)
    report = {}
    catalog = {}
    all_sponsors = set()
    with connect() as db:
        for payer in REVS:
            files, names, headers = links(db, payer)
            unique = set()
            for sponsor, label, ein, sources in records(payer, files, names, headers):
                if not (sponsor and label and ein and sources) or EXCLUDE.search(label):
                    continue
                unique.add(
                    (sponsor.strip(), label.strip(), ein, tuple(sorted(sources)))
                )
            # Intern full source IDs. Do not expose EINs in the browser catalog.
            source_ids = sorted({s for *_, ids in unique for s in ids})
            source_index = {s: i for i, s in enumerate(source_ids)}
            rows = []
            for sponsor, label, ein, ids in sorted(unique):
                rows.append([sponsor, label, ein[-4:], [source_index[s] for s in ids]])
            all_sponsors.update(r[2] for r in unique)
            catalog[payer] = [source_ids, rows]
            report[payer] = {
                "checked": len(names),
                "linked_networks": len(source_ids),
                "plan_records": len(rows),
                "sponsor_ids": len({r[2] for r in unique}),
                "multiple_files": sum(len(r[3]) > 1 for r in rows),
            }
    obj(OUT / "plans.json.gz", catalog)
    report["distinct_sponsor_ids"] = len(all_sponsors)
    report["totals"] = {
        k: sum(report[p][k] for p in REVS)
        for k in ("checked", "linked_networks", "plan_records", "multiple_files")
    }
    report["bytes"] = (OUT / "plans.json.gz").stat().st_size
    report["manifest_revision"] = RAW
    report["revisions"] = REVS
    (OUT / "audit.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    main(parser.parse_args().download)
