"""Private Oscar preliminary product review for Virginia. No plan-level prices."""

import csv
import hashlib
import json
import tempfile
from compression import zstd
from pathlib import Path

import duckdb

from scripts.broad_release import scanner
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_floridablue_rates import cached_terms
from scripts.marketplace_floridablue_verify import match
from scripts.marketplace_oscar_tx import RAW, listings, settings
from scripts.marketplace_oscar_tx_rates import BASE, INDEX, blob
from scripts.national_prices import BASE as PRACTICE
from scripts.national_registry import REG
from scripts.national_release import hashfile, screen_practices
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CONTINUITY = ROOT / "reports/national-coordination/discovery/va-routes-v2-16wo1m8s"
REPORT = "0fceb8d87174cc1b30e22fbeb57fa3e985bdaae6e463aa485deb715f5388c878"
DIGEST = "09f020d540ddc19f10d96159d2606ed3dde69a45c4289ee96320daf915e0da29"
DIR_SHA = "e6dc3dcecfcb5c0c0fde5933ce0b5200c5a239fefcbca05495dd1cc4acaa6547"
DIRECTORY = RAW / "provider-441f7b0f6dcb47de"
HEADER = "Individual Virginia"
URL = BASE + "20261201-oscar-027-in-network.json"


def route(index):
    require(
        index["reporting_entity_name"] == "oscar"
        and index["last_updated_on"] == "2026-12-01",
        "Index metadata",
    )
    found = []
    for row in index["reporting_structure"]:
        for p in row["reporting_plans"]:
            if p["plan_id"] != "25922VA001":
                continue
            require(
                p["plan_name"] == HEADER
                and p["issuer_name"] == "Oscar Insurance Company"
                and p["plan_market_type"] == "individual"
                and p["plan_id_type"] == "hios",
                "Mixed route",
            )
            found.extend(
                r["location"]
                for r in row.get("in_network_files", [])
                if "/negotiated_rates/" in r["location"]
            )
    require(found == [URL], "Mixed Oscar schedule")


def areas():
    manifest = CONTINUITY / "manifest.json"
    csvfile = CONTINUITY / "opportunities.csv"
    require(
        hashfile(manifest) == REPORT and hashfile(DIRECTORY) == DIR_SHA,
        "Oscar Virginia input drift",
    )
    evidence = json.loads(manifest.read_bytes())
    require(hashfile(csvfile) == evidence["files"][csvfile.name], "Continuity drift")
    with zstd.open(blob(INDEX), "rb") as stream:
        raw = stream.read()
    require(hashlib.sha256(raw).hexdigest() == INDEX, "Index digest")
    route(json.loads(raw))
    with csvfile.open() as f:
        for r in csv.DictReader(f):
            if r["issuer"] != "25922":
                continue
            key = r["hios_id"]
            spec = evidence["routes"][key]
            require(
                r["state"] == "VA"
                and r["year"] == "2027"
                and key.startswith("25922VA001")
                and len(key) == 14
                and r["partial"] == "0"
                and r["network"] == spec["network"] == "VAN001"
                and r["prior_name"] == HEADER
                and spec["index_sha256"] == INDEX
                and spec["files"] == {URL: DIGEST}
                and not spec["other_index_labels"],
                "Mixed continuity",
            )
            yield key, r["county"], r["network"], r["scope"]


def read_matched(d, network):
    require(network == "25922:VAN001:2027", "Oscar Virginia network")
    read_oscar(d, "VA", network, "VAN001", DIGEST, [DIRECTORY.name], "25922VA001")


def read_oscar(d, state, network, local, digest, directories, product):
    d.execute(
        """create or replace temp table matched as select distinct ? as state,2027 as "year",e.county,e.plan_id,? as network,
         e.code,i.provider,i.city,e.negotiated_type as basis,e.role,e.modifiers as modifier,e.cents,e.snapshot,e.as_of as directory_date,
         e.source_sha,e.billing_class,e.setting,'product' as disclosure_level,e.expires as expiration_date,e.service_codes
         from evidence e join identity_map i using(county,provider_id) semi join basket using(code)
         where e.network=? and e.snapshot=date '2026-12-01' and e.as_of=date '2026-12-19' and e.expires>=date '2027-01-01'
           and e.source_sha=? and e.billing_class='professional' and e.setting='both' and e.negotiation_arrangement='ffs'
           and e.negotiated_type='negotiated' and e.modifiers='' and e.cents>0 and e.service_codes!=''
           and e.shard in (from unnest(?)) and left(e.plan_id,10)=?""",
        [state, network, local, digest, directories, product],
    )


def review_product(d, state, network, records, digest, practice, source, directories):
    q = d.execute
    q(
        "create temp table catalog(plan_id varchar,county varchar,network varchar,scope varchar)"
    )
    d.executemany("insert into catalog values(?,?,?,?)", records)
    q("create temp view plans as select distinct county,network from catalog")
    q(
        "create temp table files as select ? as network,? as digest,date '2026-12-01' as snapshot,'single network' as scope",
        [network, digest],
    )
    q(
        "create temp table raw as select *,? digest from read_parquet(?)",
        [digest, str(practice)],
    )
    screen_practices(d, state, scanner())
    q("alter table providers rename to identity_map")
    q(
        """create temp table target as select county,provider_id,role,code,cents from screened join identity_map using(county,org)
         where basis='negotiated' and modifier='' and code in (from unnest(?))
         qualify count(distinct cents)over(partition by county,provider_id,role,code)=1""",
        [codes()],
    )
    for table in ["providers", "rates", "rate_providers"]:
        d.read_parquet(source / (table + ".parquet")).create_view(table)
    settings(d)
    q(
        "create temp table registered as from read_parquet(?) semi join providers using(npi) where state=? and kind='1'",
        [str(REG / "registry.parquet"), state],
    )
    q("create temp view sought as select distinct npi from registered")
    q(
        "create temp table combined(npi varchar, postal varchar,city varchar,as_of date,plan_id varchar,kind varchar,tier varchar,shard varchar)"
    )
    for path in directories:
        listings(d, path, state)
        q("insert into combined from directory")
        q("drop table directory")
    q("alter table combined rename to directory")
    match(d, state)
    q(
        """create temp table evidence as select s.*,c.network,c.scope,date '2026-12-01' snapshot,? source_sha
    from supported s join catalog c using(plan_id,county)""",
        [digest],
    )
    counts = q("""select count(*),count(distinct npi),count(distinct plan_id),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),
         min(as_of)::varchar,max(as_of)::varchar,min(expires)::varchar,max(expires)::varchar from evidence""").fetchone()
    return counts


def run():
    records = list(areas())
    require(len(records) == len(set(records)) == 481, "Virginia exposure")
    practice = PRACTICE / "VA" / (DIGEST + ".parquet")
    expected = json.loads((CONTINUITY / "manifest.json").read_bytes())["inputs"][
        str(practice)
    ]
    require(hashfile(practice) == expected, "Practice drift")
    source = cached_terms("oscartx", HEADER, DIGEST, "Oscar Health", "2026-12-01")
    with duckdb.connect(
        config={
            "threads": 1,
            "max_temp_directory_size": "0GB",
            "memory_limit": "1500MB",
        }
    ) as d:
        counts = review_product(
            d, "VA", "VAN001", records, DIGEST, practice, source, [DIRECTORY]
        )
        print(counts, flush=True)
        require(counts[0], "No qualifying witnesses")
        registry = hashfile(REG / "registry.parquet")
        with reservation(35000000):
            out = Path(
                tempfile.mkdtemp(
                    prefix="oscar-va-",
                    dir=data_directory(ROOT / "reports/national-discovery"),
                )
            )
            for name in ["catalog", "units", "identity_map", "evidence"]:
                d.execute(
                    "copy (from " + name + " order by all) to ? (compression zstd)",
                    [str(out / (name + ".parquet"))],
                )
            proof = out / "evidence.json"
            proof.write_text(
                json.dumps(
                    {
                        "state": "VA",
                        "network": "VAN001",
                        "source": str(source),
                        "url": URL,
                        "index": INDEX,
                        "sha256": DIGEST,
                        "registry": registry,
                        "directory_hash": DIR_SHA,
                        "practice": expected,
                        "report": REPORT,
                        "counts": counts,
                        "scope": "Preliminary product-only professional rates",
                        "files": {p.name: hashfile(p) for p in out.glob("*.parquet")},
                    },
                    indent=2,
                )
            )
            print(out, hashfile(proof), flush=True)


if __name__ == "__main__":
    run()
