"""Match Florida Blue 2027 OPD participation to retained medical product routes."""

import csv
import hashlib
import json
import re
import shutil
import sys
import tempfile
from compression import zstd
from pathlib import Path

import duckdb

from scripts.marketplace_bcbstx import MANIFEST, RAW
from scripts.marketplace_floridablue_rates import PANELS
from scripts.national_batch import OUT
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

NOV = "ba384d8c4f5b7b5334061bf42e6237bf555e014628eb19ace4ef06094d5af2dd"
DEC = "ffb2b5286d4a8330288688bd251f6831996e31af921cb027c4efc8cc5cdc1735"
MR = "6e7cc9ffc5ee2d0fb3d1ba5bb6037860a377e07d858d65904560f6650a7e7fbb"
BASE = "https://d1hgtx7rrdl2cn.cloudfront.net/mrf/inn/"


def products(index, day):
    require(
        index["last_updated_on"] == day
        and index["reporting_entity_name"] == "FloridaBlue",
        "Wrong Florida index",
    )
    result = {p: set() for p in PANELS}
    for row in index["reporting_structure"]:
        medical = {
            f["location"]
            for f in row.get("in_network_files", [])
            if f["location"].startswith(BASE)
        }
        if not medical:
            continue
        for plan in row["reporting_plans"]:
            if (
                plan.get("plan_market_type") != "individual"
                or plan.get("issuer_name") != "Florida Blue"
                or plan.get("plan_id_type") != "hios"
                or not re.fullmatch(
                    "(?:30252|16842)FL[0-9]{3}", plan.get("plan_id", "")
                )
            ):
                continue
            for panel, (label, *_) in PANELS.items():
                if plan["plan_name"] == label:
                    require(
                        medical
                        == {
                            BASE + "FloridaBlue_" + panel + "_in-network-rates.json.gz"
                        },
                        "Ambiguous medical route",
                    )
                    result[panel].add(plan["plan_id"])
    return result


def rules(src):
    with zstd.open(ROOT / "archive/blobs/ba" / (NOV + ".json.zst"), "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == NOV, "November index drift")
    before = products(json.loads(raw), "2026-11-21")
    path = src / "FloridaBlue_Health-Insurance-Issuer_index.json"
    require(hashfile(path) == DEC, "December index drift")
    after = products(json.loads(path.read_bytes()), "2026-12-21")
    require(before == after and all(before.values()), "Product change")
    return before


def extract(d, path, state="FL"):
    d.execute(
        """insert into addresses
       select distinct npi,type,p.plan_id,p.network_tier,last_updated_on,a.zip[:5],upper(trim(a.city)),a.address,filename
       from (select npi,type,plans,addresses,last_updated_on,parse_filename(filename) filename
        from read_json(?,filename=true,format='array',columns={npi:'VARCHAR',type:'VARCHAR',last_updated_on:'DATE',
        addresses:'STRUCT(address VARCHAR,state VARCHAR,city VARCHAR,zip VARCHAR)[]',
        plans:'STRUCT(plan_id VARCHAR,plan_id_type VARCHAR,years INTEGER[],network_tier VARCHAR)[]'})
        semi join sought using(npi)
        where type in ('INDIVIDUAL','FACILITY','GROUP') and last_updated_on between date '2025-12-25' and date '2026-12-25')
       cross join unnest(plans) t(p) cross join unnest(addresses) u(a)
       where p.plan_id_type='HIOS-PLAN-ID' and list_contains(p.years,2027) and p.network_tier='PREFERRED'
         and a.state=? and p.plan_id in (select distinct plan_id from catalog)""",
        [str(path), state],
    )


def run(src, manifest):
    product = rules(src)
    require(
        hashfile(manifest) == MANIFEST and hashfile(src / "index.json") == MR,
        "Directory manifest drift",
    )
    with manifest.open() as f:
        items = {r["source"]: r for r in csv.DictReader(f)}
    urls = [
        url.replace("http://", "https://")
        for url in json.loads((src / "index.json").read_bytes())["provider_urls"]
        if "/OPD_Providers_" in url
    ]
    require(len(urls) == len(set(urls)) == 45, "Incomplete OPD index")
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "1700MB",
            "max_temp_directory_size": "0GB",
        }
    ) as d:
        q = d.execute
        q(
            "create temp table catalog(plan_id varchar,network varchar,county varchar,panel varchar)"
        )
        q("create temp table sought(npi varchar)")
        for tag, (label, _, name, network, sha) in PANELS.items():
            q(
                """insert into catalog select distinct plan_id,network,county,? from read_parquet(?)
               where network=? and network_name=? and starts_with("name",?) and year=2027 and evidence='network-name match'
                 and left(plan_id,10) in (from unnest(?))""",
                [
                    tag,
                    str(STAGE / "FL/plans.parquet"),
                    network,
                    name,
                    label + " ",
                    sorted(product[tag]),
                ],
            )
            q(
                "insert into sought select distinct npi from read_parquet(?)",
                [str(OUT / sha / "providers.parquet")],
            )
        print(
            q(
                "select panel,count(distinct plan_id),count(*) from catalog group by all"
            ).fetchall(),
            flush=True,
        )
        q(
            "create temp table addresses(npi varchar,kind varchar,plan_id varchar,tier varchar,as_of date,postal varchar,city varchar,address varchar,shard varchar)"
        )
        for i, url in enumerate(urls, 1):
            item = items[url]
            path = RAW / item["name"]
            require(hashfile(path) == item["sha256"], "OPD drift")
            extract(d, path)
            if i % 5 == 0:
                print(
                    i,
                    q(
                        "select count(*),count(distinct npi),count(distinct plan_id) from addresses"
                    ).fetchall(),
                    flush=True,
                )
        with reservation(300_000_000):
            out = Path(
                tempfile.mkdtemp(
                    prefix="floridablue-",
                    dir=data_directory(ROOT / "reports/national-discovery"),
                )
            )
            print(out, flush=True)
            for table in ["catalog", "addresses"]:
                q(
                    "copy (from " + table + " order by all) to ? (compression zstd)",
                    [str(out / (table + ".parquet"))],
                )
            shutil.copyfile(src / "attempts.json", out / "attempts.json")
            (out / "evidence.json").write_text(
                json.dumps(
                    {
                        "indexes": [NOV, DEC, MR],
                        "products": {k: sorted(v) for k, v in product.items()},
                        "files": {u: items[u]["sha256"] for u in urls},
                        "hashes": {p.name: hashfile(p) for p in out.iterdir()},
                    },
                    indent=2,
                )
            )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
