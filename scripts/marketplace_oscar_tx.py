"""Oscar private exact ID, directory, clinician and product-rate corroboration."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb
import ijson

from scripts import wa_lookup as wa
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_bcbstx_verify import ORG
from scripts.marketplace_floridablue_verify import match, terms
from scripts.marketplace_oscar_tx_rates import INDEX, PANELS, cache
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/parity20"
PLANS = RAW / "plan-96efab37396cbdec"
PLAN_HASH = "4d83095b40aafcf72ec6ea3f6a3c63750116da6f77c1218ae38344c11ca6121e"
DIRECTORIES = {
    "HMO": (
        "provider-095d33ab3a470c9b",
        "31",
        "6ea47e10d7d368717dc968d7016e29b48feff366f8cbe6f4ff095e649e0d039d",
    ),
    "EPO": (
        "provider-72d3cbd7e06550a3",
        "32",
        "2eb42d43e540822ffa5c0e1cba58a25f7862434b26f7b571d239b16c61cdbf0b",
    ),
}


def settings(d):
    # Universal terms must be singletons. For two explicit and disjoint POS
    # lists, require exactly one row compatible with the service's role.
    terms(d)
    q = d.execute
    q("create temp table wanted(code varchar,role varchar,places varchar[])")
    d.executemany(
        "insert into wanted values(?,?,?)",
        [
            (code, role, list(places))
            for code in codes()
            for role, mode, places in wa.rules(
                "CPT" if code.isdigit() else "HCPCS", code
            )
            if not mode and places
        ],
    )
    q("""insert into applicable
       with paired as (select rate_group_id from rates group by 1 having count(*)=2 and
         count(distinct billing_code)=1 and count(distinct billing_code_type)=1 and
         bool_and(coalesce(billing_class='professional' and negotiation_arrangement='ffs' and negotiated_type='negotiated'
          and setting='both' and regexp_full_match(service_codes,'[0-9]{2}(,[0-9]{2})*') and modifiers=''
          and (billing_code_type='HCPCS' or (billing_code_type='CPT' and regexp_full_match(billing_code,'[0-9]{5}')))
          and isfinite(negotiated_rate) and negotiated_rate>=0.2
          and abs(round(negotiated_rate*100)-negotiated_rate*100)<1e-7
          and try_cast(expiration_date as date)>=date '2027-01-01',false))
         and not list_has_any(string_split(min(service_codes),','),string_split(max(service_codes),',')))
        select rate_group_id,code,role,round(negotiated_rate*100)::bigint cents,service_codes,setting,
          expiration_date::date expires,billing_class,modifiers,negotiation_arrangement,negotiated_type
        from rates join paired using(rate_group_id) join wanted on billing_code=code
        where list_has_any(string_split(service_codes,','),places)
        qualify count(*) over(partition by rate_group_id,role)=1""")


def plans(data, product):
    names = {}
    for row in data:
        key = row["plan_id"]
        if key.startswith(product) and 2027 in row["years"]:
            require(
                len(key) == 14
                and row["plan_id_type"] == "HIOS-PLAN-ID"
                and row["network"] == [{"network_tier": "PREFERRED"}]
                and key not in names,
                "Plan conflict",
            )
            names[key] = row["marketing_name"]
    return names


def listings(d, path, state="TX"):
    # Directory NPIs can have multiple addresses and different plan subsets.
    # Filter the address first, then expand each distinct plan set once.
    wanted = set(
        d.execute(
            """select npi,postal,upper(trim(city)) from registered semi join sought using(npi)
     where kind='1' and state=?""",
            [state],
        ).fetchall()
    )
    accepted = {
        r[0] for r in d.execute("select distinct plan_id from catalog").fetchall()
    }
    addresses = set()
    with path.open("rb") as f:
        for item in ijson.items(f, "item"):
            npi = item["npi"]
            day = item["last_updated_on"]
            if item["type"] != "INDIVIDUAL" or not "2025-12-25" <= day <= "2026-12-25":
                continue
            sites = {
                (npi, a["zip"][:5], a["city"].strip().upper())
                for a in item["addresses"]
                if a["state"] == state
            }
            local = sites & wanted
            if not local:
                continue
            plans = tuple(
                sorted(
                    {
                        p["plan_id"]
                        for p in item["plans"]
                        if p["plan_id_type"] == "HIOS-PLAN-ID"
                        and p["network_tier"] == "PREFERRED"
                        and 2027 in p["years"]
                        and p["plan_id"] in accepted
                    }
                )
            )
            for key in local:
                if plans:
                    addresses.add((*key, day, plans))
    d.execute(
        """create temp table directory as
        select npi,postal,city,as_of::date as_of,unnest(string_split(ids,',')) plan_id,
           'INDIVIDUAL' kind,'PREFERRED' tier,? as shard from (
           select unnest(?) npi,unnest(?) postal,unnest(?) city,unnest(?) as_of,unnest(?) ids)""",
        [
            path.name,
            *[[r[i] for r in addresses] for i in range(4)],
            [",".join(r[4]) for r in addresses],
        ],
    )


def panel(d, tag, stage, identity, source):
    product, network, _, sha = PANELS[tag]
    filename, _, digest = DIRECTORIES[tag]
    require(hashfile(RAW / filename) == digest, "Directory drift")
    names = plans(json.loads(PLANS.read_bytes()), product)
    q = d.execute
    q(
        """create temp table catalog as select distinct plan_id,name,county,network from read_parquet(?)
       where year=2027 and network=? and network_name=? and evidence='network-name match' and left(plan_id,10)=?""",
        [str(stage / "plans.parquet"), network, "Individual Texas " + tag, product],
    )
    require(
        names
        and q("select distinct plan_id,name from catalog order by 1").fetchall()
        == sorted(names.items()),
        "Catalog discrepancy",
    )
    for table in ["rates", "providers", "rate_providers"]:
        d.read_parquet(source / (table + ".parquet")).create_view(table)
    d.read_parquet(identity).create_view("identity_map")
    d.read_parquet(REG / "registry.parquet").create_view("registered")
    q(
        """create temp table target as select county,provider_id,role,code,cents[1] cents from read_parquet(?)
              semi join catalog using(county,network) where network=? and scope='single network' and basis='negotiated'
              and sources=[?] and len(cents)=1 and modifier='' and snapshot=date '2026-12-01' and code in (from unnest(?))""",
        [str(stage / "prices.parquet"), network, sha, codes()],
    )
    settings(d)
    q("""create temp table sought as select distinct npi from providers p join registered r using(npi)
       join identity_map i on i.org='t'||replace(p.tin,'-','') and i.county=r.county
          and upper(trim(i.city))=upper(trim(r.city))
       semi join target t on t.county=i.county and t.provider_id=i.provider_id
       where tin_type='ein' and r.kind='1' and r.state='TX'""")
    listings(d, RAW / filename)
    print(
        tag,
        q("select count(*),count(distinct plan_id) from directory").fetchall(),
        flush=True,
    )
    match(d, "TX")
    print(
        tag,
        q("""select count(distinct plan_id),count(distinct (plan_id,county)),count(distinct (plan_id,county,code)),
       count(distinct (plan_id,county,code)) filter(practices>=3),count(distinct npi),count(distinct provider_id),
       count(distinct(plan_id,county)) filter(code='99213') from supported join units using(plan_id,county,code,role)""").fetchall(),
        flush=True,
    )


def run(identity, stage):
    hashes = json.loads((stage / "snapshot.json").read_bytes())["sha256"]
    require(
        hashfile(identity) == ORG
        and hashfile(PLANS) == PLAN_HASH
        and all(hashfile(stage / name) == sha for name, sha in hashes.items()),
        "Input drift",
    )
    registry = hashfile(REG / "registry.parquet")
    out = None
    for tag in PANELS:
        source, url = cache(tag)
        with duckdb.connect(
            config={
                "threads": 1,
                "preserve_insertion_order": False,
                "memory_limit": "2600MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            panel(d, tag, stage, identity, source)
            with reservation(250_000_000):
                if out is None:
                    out = Path(
                        tempfile.mkdtemp(
                            prefix="oscar-tx-",
                            dir=data_directory(ROOT / "reports/national-discovery"),
                        )
                    )
                    print(out, flush=True)
                for table in ["catalog", "units", "supported", "listed"]:
                    d.execute(
                        "copy (from "
                        + table
                        + " order by all) to ? (compression zstd)",
                        [str(out / (tag + "-" + table + ".parquet"))],
                    )
                (out / (tag + "-evidence.json")).write_text(
                    json.dumps(
                        {
                            "product": PANELS[tag][0],
                            "network": PANELS[tag][1],
                            "sha256": PANELS[tag][-1],
                            "source": str(source),
                            "url": url,
                            "index": INDEX,
                            "directory": DIRECTORIES[tag],
                            "identity": ORG,
                            "registry": registry,
                            "stage": str(stage),
                            "candidate": hashes,
                            "plan_file": PLAN_HASH,
                            "link": "product-level prices with plan-specific preferred clinician listing",
                            "files": {
                                p.name: hashfile(p)
                                for p in out.glob(tag + "-*.parquet")
                            },
                        },
                        indent=2,
                    )
                )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
