"""Ambetter Kentucky medical candidate, separate continuing and newly filed products."""

import csv
import hashlib
import json
import sys
import tempfile
from compression import zstd
from pathlib import Path

import duckdb

from scripts.broad_release import scanner
from scripts.broad_roster import ROLES
from scripts.marketplace_ambetter_ky_directory import compact
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_bcbstx_verify import terms
from scripts.marketplace_floridablue_rates import cached_terms
from scripts.marketplace_floridablue_verify import match
from scripts.national_ambetter_network import PRODUCTS
from scripts.national_prices import BASE
from scripts.national_registry import REG
from scripts.national_release import hashfile, screen_practices
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

INDEX = "e874729173aeabb388d93d00c714147522b05b41071f524905ec8219528342e0"
SHA = "6f3c0799e8b8013520ad5adbc3429025640817ac6660b7b222bc0638430e727b"
ENTITY = "Centene Management Company LLC"
ORIGIN = (
    "https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/"
)
URL = ORIGIN + "2026-12-02_centene-management-company-llc_ambetter-ky_in-network.json"
CATALOG = ROOT / "raw/parity20/plan-ce4321371c255ac9"
PRACTICE = BASE / "KY" / (SHA + ".parquet")
PIN = {
    "plans": "d2aee40372c651dcf0b22db2f456e004b9364f00a1e0e47d08b9bdd4fbbe1ed8",
    "routes": "2173851c1f5b8a8169b660474766fa3099d37cc0d4fdbdbbf7eacce0d1999efe",
    "areas": "68244c89d0281d214997fbebaa19ea9916f414691ba119869a6678958a0b29a2",
    "directory": "52f7987609886e23e397b711b70bc95aca6220cbd42f9b7978daeffd316e3442",
    "practice": "e97385a9b292caf09735d705fd10efbb6099a415909aa6e5006e2cbedcbeac03",
    "filings": "4746eb7323d56b689d19451331a76a76278b81768ef28a36946d8ab8bc3ffde4",
}


def indexed(index):
    require(
        index["last_updated_on"] == "2026-12-03"
        and index["reporting_entity_name"] == ENTITY,
        "Wrong medical index",
    )
    result = []
    for row in index["reporting_structure"]:
        for p in row["reporting_plans"]:
            if p["plan_id"] not in ("72001KY002", "72001KY003") or not row.get(
                "in_network_files"
            ):
                continue
            require(
                p["plan_market_type"] == "individual"
                and p["plan_id_type"] == "hios"
                and p["issuer_name"] == "Ambetter from Centene"
                and p["plan_name"].startswith("Ambetter KY ")
                and [s["location"] for s in row["in_network_files"]] == [URL],
                "Mixed product mapping",
            )
            result.append((p["plan_id"], p["plan_name"].removeprefix("Ambetter KY ")))
    return result


def catalog(folder, filing, directory):
    paths = {
        "plans": CATALOG,
        "areas": folder / "opportunities.csv",
        "routes": folder / "routes.json",
        "directory": directory / "evidence.json",
        "practice": PRACTICE,
        "filings": filing,
    }
    require({k: hashfile(v) for k, v in paths.items()} == PIN, "Input drift")
    proof = json.loads(paths["directory"].read_bytes())
    _, counties = compact()
    require(
        proof["sha256"] == hashfile(directory / "directory.parquet")
        and proof["plans"] == sorted(PRODUCTS["KY"])
        and proof["compact"] == counties,
        "Directory drift",
    )
    with zstd.open(ROOT / "archive/blobs/e8" / (INDEX + ".json.zst"), "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == INDEX, "Index drift")
    pairs = indexed(json.loads(raw))
    filings = json.loads(filing.read_bytes())
    routes = json.loads(paths["routes"].read_bytes())["plans"]
    plans = {}
    for p in json.loads(CATALOG.read_bytes()):
        key = p["plan_id"]
        if not key.startswith("72001KY") or 2027 not in p["years"]:
            continue
        name = p["marketing_name"]
        prior = 2026 in p["years"]
        approval = filings[key]
        require(
            key not in plans
            and p["plan_id_type"] == "HIOS-PLAN-ID"
            and p["network"] == [{"network_tier": "PREFERRED"}]
            and pairs.count((key[:10], name)) == 1
            and approval["hios_id"] == key
            and approval["serff"] == "CECO-134899912"
            and approval["decision"]["filing"] == "2026-010890-R"
            and approval["name"] == name.replace("$0 Rx", "0 Rx")
            and routes[key]["network"] == "KYN001"
            and routes[key]["files"] == {URL: SHA}
            and routes[key]["level"] == "inferred product link",
            "Plan mismatch " + key,
        )
        plans[key] = (name, prior)
    require(set(plans) == PRODUCTS["KY"], "Wrong plan set")
    seen = set()
    with paths["areas"].open() as f:
        for r in csv.DictReader(f):
            if r["issuer"] != "72001":
                continue
            key = r["hios_id"]
            name, prior = plans[key]
            county = r["county"]
            require(
                (key, county) not in seen
                and r["state"] == "KY"
                and r["year"] == "2027"
                and r["network"] == "KYN001"
                and r["service_area"] == "KYS001"
                and r["partial"] == "0"
                and county in counties
                and r["scope"]
                == ("same plan network area and ZIPs" if prior else "new plan")
                and (not prior or r["prior_name"] == "Premier"),
                "Service area mismatch " + key,
            )
            seen.add((key, county))
            yield (
                key,
                name,
                county,
                r["network"],
                prior,
                r["review"],
                int(r["screen_codes"]),
            )
    require(len(seen) == 22 * 108, "Incomplete service area")


def run(folder, filing, directory):
    records = list(catalog(folder, filing, directory))
    source = cached_terms("ambetterky", "Exchange KY", SHA, ENTITY, "2026-12-02")
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "1500MB",
            "max_temp_directory_size": "0GB",
        }
    ) as d:
        q = d.execute
        q(
            "create temp table catalog(plan_id varchar,name varchar,county varchar,network varchar,continuing boolean,review varchar,screen_codes int)"
        )
        d.executemany("insert into catalog values(?,?,?,?,?,?,?)", records)
        q("create temp view plans as select distinct network,county from catalog")
        q(
            """create temp table files as select 'KYN001' network,? digest,date '2026-12-02' as snapshot,'provider scope unverified' as scope""",
            [SHA],
        )
        q(
            """create temp table raw as select *,? digest from read_parquet(?)""",
            [SHA, str(PRACTICE)],
        )
        screen_practices(d, "KY", scanner())
        q("alter table providers rename to identity_map")
        q(
            """create temp table target as select county,provider_id,role,code,cents from screened join identity_map using(county,org)
             where basis='negotiated' and modifier='' and code in (from unnest(?))""",
            [codes()],
        )
        for name in ["providers", "rate_providers"]:
            d.read_parquet(source / (name + ".parquet")).create_view(name)
        d.read_parquet(REG / "registry.parquet").create_view("registered")
        q(
            """create temp table rates as select * replace(try_strptime(expiration_date,'%m/%d/%Y')::date as expiration_date)
            from read_parquet(?)""",
            [str(source / "rates.parquet")],
        )
        q("create temp table held(rate_group_id bigint)")
        terms(d)
        q("create temp table allowed(role varchar,prefix varchar)")
        d.executemany(
            "insert into allowed values(?,?)",
            [
                (role, key)
                for (role,) in q("select distinct role from applicable").fetchall()
                for key in ROLES[role]
            ],
        )
        q(
            """create temp table directory as select npi,postal,city,shard,as_of,plan_id,'INDIVIDUAL' kind,'PREFERRED' tier
           from read_parquet(?) join catalog using(county)""",
            [str(directory / "directory.parquet")],
        )
        match(d, "KY")
        q(
            """create temp table evidence as select s.*,c.network,c.continuing,c.review,c.screen_codes,
           r.modifiers,r.billing_class,r.setting,r.negotiated_type,r.negotiation_arrangement,date '2026-12-02' as snapshot,
           ? as source_sha from supported s join catalog c using(plan_id,county) join rates r using(rate_group_id)""",
            [SHA],
        )
        results = q("""select continuing,review,count(distinct plan_id),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),
            count(distinct(plan_id,county,code)) filter(practices>=3),count(distinct(plan_id,county)) filter(code='99213')
            from units join catalog using(plan_id,county,network) group by all order by all""").fetchall()
        print(results, flush=True)
        registry = hashfile(REG / "registry.parquet")
        with reservation(80_000_000):
            out = Path(
                tempfile.mkdtemp(
                    prefix="ambetter-ky-review-",
                    dir=data_directory(ROOT / "reports/national-discovery"),
                )
            )
            for name in ["units", "catalog", "identity_map", "evidence"]:
                q(
                    "copy (from " + name + " order by all) to ? (compression zstd)",
                    [str(out / (name + ".parquet"))],
                )
            (out / "evidence.json").write_text(
                json.dumps(
                    {
                        "inputs": PIN,
                        "registry": registry,
                        "index": INDEX,
                        "sha256": SHA,
                        "url": URL,
                        "directory": str(directory),
                        "source": str(source),
                        "continuity": str(folder),
                        "scope": "Preliminary county and inferred product only. No direct plan link or verified offer.",
                        "results": results,
                        "files": {p.name: hashfile(p) for p in out.glob("*.parquet")},
                    },
                    indent=2,
                )
            )
            print(out, flush=True)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
