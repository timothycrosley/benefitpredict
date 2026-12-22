"""Local-only Washington workplace network benchmarks. No publication commands."""
import argparse
import gzip
import hashlib
import json
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

import duckdb

REV = "d707d21d5e37014eed97cb27a5367d612a2a6839"
SOURCE = f"https://huggingface.co/datasets/ratecommons/cigna/tree/{REV}/serving"
ROOT = Path("/mnt/benefitpredict/staging/wa-ratecommons-pilot")
NETWORKS = {
    "national-oap": "National OAP",
    "national-ppo": "National PPO",
    "localplus": "LocalPlus",
    "washington-gppo-direct": "Washington GPPO Direct",
}
PARTS = [f"part-{i:02}.parquet" for i in range(16)]
PREFIX = "releases/wa-workplace-cigna-2026.10.1/WA"


def guard():
    mount = Path("/mnt/benefitpredict")
    device = Path("/dev/disk/by-id/nvme-Samsung_SSD_990_PRO_with_Heatsink_4TB_S7DSNJ0Y300983L")
    subprocess.run(["mountpoint", "-q", mount], check=True)
    fields = subprocess.check_output(
        ["findmnt", "-nro", "SOURCE,FSTYPE,LABEL,UUID", "-M", mount], text=True
    ).split()
    if fields != [str(device.resolve(strict=True)), "ext4", "benefitpredict",
                  "5ed5b8e7-2c95-463e-9dcb-4becaad8528b"]:
        raise RuntimeError("Unexpected data volume")
    subprocess.run(["test", "-w", mount], check=True)
    if ROOT.resolve() != ROOT or Path("build/rc").resolve() != ROOT:
        raise RuntimeError("Link ignored build/rc to the pilot directory first")
    if shutil.disk_usage(mount).free < 450_000_000_000:
        raise RuntimeError("Need 50 GB headroom above the reserve")


def inputs(folder, download):
    metadata = folder / "source.json"
    if download:
        url = f"https://huggingface.co/api/datasets/ratecommons/cigna/revision/{REV}?blobs=true"
        metadata.write_bytes(subprocess.check_output(["curl", "-fsSL", url]))
    repo = json.loads(metadata.read_text())
    if repo["sha"] != REV:
        raise ValueError("Unexpected revision")
    files = {f["rfilename"]: f for f in repo["siblings"]}
    names = ["network", "ns", "code", "pli_pg", "price_term"]
    paths = {f"{name}.parquet": f"{name}.parquet" for name in names}
    paths.update({f"{name}.parquet": f"{name}/state=WA/data_0.parquet"
                  for name in ("pg_npi", "ps_pli")})
    paths.update({part: f"rate/{part}" for part in PARTS})
    for name, remote in paths.items():
        file = folder / name
        if download and not file.exists():
            tmp = file.with_suffix(".partial")
            url = SOURCE.replace("/tree/", "/resolve/") + "/" + remote
            subprocess.run(["curl", "-fsSL", "--retry", "3", url, "-o", tmp], check=True)
            tmp.rename(file)
        with file.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != files["serving/" + remote]["lfs"]["sha256"]:
            raise ValueError(f"Input checksum failed for {name}")
    return sum((folder / name).stat().st_size for name in paths)


def prepare(db, folder):
    for name in ("network", "ns", "code", "pli_pg", "pg_npi", "ps_pli", "price_term"):
        db.execute(f"create view {name} as from '{folder}/{name}.parquet'")
    db.execute("create table selected(id utinyint, label varchar, filename varchar)")
    for i, (slug, label) in enumerate(NETWORKS.items()):
        filename = f"2026-10-01_cigna-health-life-insurance-company_{slug}_in-network-rates.json.gz"
        db.execute("insert into selected values (?, ?, ?)", [i, label, filename])
    db.execute("""
        create table routes as
        select distinct ns_id, id from ns join network using(network_id)
        join selected on file_names = [filename];
        create table wa as
        select distinct ps_id, dense_rank() over(order by pg_id)::integer as grp
        from ps_pli join pli_pg using(pli_id) semi join pg_npi using(pg_id);
        create table terms as
        select pt_id, negotiated_type as basis, rate_e4
        from price_term where billing_class = 'professional'
          and negotiated_type in ('negotiated','fee schedule')
          and rate_e4 >= 2000 and len(billing_code_modifier) = 0
          and list_contains(service_code, '11') and release='2026-10';
        create table eligible as
        select distinct code_id, billing_code as number from code
        where release='2026-10' and negotiation_arrangement='ffs'
          and ((billing_code_type='CPT' and regexp_full_match(billing_code,'[0-9]{5}'))
            or (billing_code_type='HCPCS' and regexp_full_match(billing_code,'[A-CE-Z][0-9]{4}')));
    """)
    if db.execute("select count(distinct id) from routes").fetchone()[0] != len(NETWORKS):
        raise ValueError("Incomplete network mapping")


def summarize(db, part):
    # Each code lives in exactly one source part. Collapse repeated links before
    # expanding provider lists, then give every WA billing group one vote.
    db.execute(f"""
        create or replace temp table matching as
        select distinct number, ps_id, ns_id, basis, rate_e4
        from '{part}' join eligible using(code_id) join terms using(pt_id)
        semi join wa using(ps_id) semi join routes using(ns_id)
    """)
    return db.execute("""
        with amounts as (
          select distinct number, id, basis, grp, rate_e4
          from matching join routes using(ns_id) join wa using(ps_id)
        ), groups_wa as (
          select number, id, basis, grp, median(rate_e4) as amount
          from amounts group by all
        )
        select number, id, basis, count(*)::integer as groups,
          round(quantile_cont(amount, .25)/100)::bigint as p25,
          round(median(amount)/100)::bigint as p50,
          round(quantile_cont(amount, .75)/100)::bigint as p75
        from groups_wa group by all having count(*) >= 3
    """).fetchall()


def package(db, rows, out):
    hf = out / "hf/WA"
    web = out / "r2" / PREFIX
    hf.mkdir(parents=True)
    web.mkdir(parents=True)
    db.execute("""create table prices(code varchar, network utinyint, basis varchar,
                groups integer, p25 bigint, p50 bigint, p75 bigint,
                primary key(code,network,basis))""")
    db.executemany("insert into prices values (?,?,?,?,?,?,?)", rows)
    for name, query in [("prices", "from prices order by code, network, basis"),
                        ("networks", "from selected order by id")]:
        db.execute(f"copy ({query}) to '{hf}/{name}.parquet' (format parquet, compression zstd, compression_level 19)")
    buckets = defaultdict(dict)
    for code, net, basis, count, lo, mid, hi in db.execute(
            f"from '{hf}/prices.parquet' order by code, network, basis").fetchall():
        if not 20 <= lo <= mid <= hi or count < 3:
            raise ValueError(code)
        buckets[code[:2]].setdefault(code, []).append(
            [net, int(basis == "fee schedule"), count, lo, mid, hi])
    catalog = {"source": SOURCE, "license": "CC BY 4.0", "release": "2026-10",
               "networks": [r[0] for r in db.execute(
                   f"select label from '{hf}/networks.parquet' order by id").fetchall()],
               "prefixes": sorted(buckets)}
    for key, data in [("index", catalog), *buckets.items()]:
        raw = json.dumps(data, separators=(",", ":")).encode()
        compressed = gzip.compress(raw, compresslevel=9, mtime=0)
        file = web / f"{key}.json.gz"
        file.write_bytes(compressed)
        if json.loads(gzip.decompress(file.read_bytes())) != data:
            raise ValueError(file)
    shutil.copyfile("docs/wa-ratecommons-card.md", hf.parent / "README.md")
    report = {"rows": len(rows), "codes": sum(map(len, buckets.values())),
              "by_network": db.execute("select network,basis,count(*) from prices group by all order by all").fetchall()}
    for name in ("hf", "r2"):
        sizes = [p.stat().st_size for p in (out / name).rglob("*") if p.is_file()]
        report[name] = dict(bytes=sum(sizes), objects=len(sizes), largest=max(sizes))
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    guard()
    folder = ROOT / "input"
    folder.mkdir(exist_ok=True)
    size = inputs(folder, args.download)
    db = duckdb.connect(config={"threads": 4, "memory_limit": "8GB",
                                "temp_directory": str(ROOT / "scratch"),
                                "max_temp_directory_size": "30GB"})
    prepare(db, folder)
    rows = []
    for name in PARTS:
        guard()
        rows.extend(summarize(db, folder / name))
        print(name, len(rows), flush=True)
    out = ROOT / "candidate"
    report = package(db, rows, out)
    report["source_bytes"] = size
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
