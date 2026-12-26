"""Independently replay Oscar group, price, practice, and listing joins."""

import json
import sys
from pathlib import Path

import duckdb

from scripts.marketplace_oscar_tx import DIRECTORIES, PLAN_HASH
from scripts.marketplace_oscar_tx_expand import NETWORKS, route
from scripts.marketplace_oscar_tx_rates import INDEX, PANELS
from scripts.national_release import hashfile
from scripts.national_verify import require


def check(folder, identity=None):
    for proof in sorted(folder.glob("*-evidence.json")):
        info = json.loads(proof.read_bytes())
        tag = proof.name.split("-")[0]
        if tag in PANELS:
            product, network, _, sha = PANELS[tag]
            products = [product]
            directory = DIRECTORIES[tag]
            held = []
        else:
            _, _, network, products, sha, *directory = NETWORKS[tag]
            _, held = route(tag)
        path = identity if identity else Path(info["identity_path"])
        require(
            info.get("group", "accepted") == "accepted"
            and info["index"] == INDEX
            and list(directory) == info["directory"]
            and info["plan_file"] == PLAN_HASH
            and info["network"] == network
            and info["sha256"] == sha
            and info["identity"] == hashfile(path),
            "Wrong report",
        )
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1600MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            q = d.execute
            for name in ["catalog", "supported", "units", "listed"]:
                file = folder / (tag + "-" + name + ".parquet")
                require(info["files"][file.name] == hashfile(file), "Report drift")
                d.read_parquet(file).create_view(name)
            source = Path(info["source"])
            meta = json.loads((source / "evidence.json").read_bytes())
            require(meta["inputs"]["digest"] == sha, "Disclosure drift")
            for name in ["providers", "rate_providers", "rates"]:
                file = source / (name + ".parquet")
                require(meta["hashes"][file.name] == hashfile(file), "Normalized drift")
                d.read_parquet(file).create_view(name)
            require(
                not q(
                    "select 1 from catalog where left(plan_id,10) not in (from unnest(?)) or network!=? limit 1",
                    [sorted(set(products) - set(held)), network],
                ).fetchall(),
                "Unverified route",
            )
            require(
                not q("""select 1 from supported anti join listed using(npi,postal,city,shard,as_of,plan_id,county)
                limit 1""").fetchall(),
                "Missing listing",
            )
            require(
                not q(
                    """select 1 from supported anti join (
                select npi,provider_group_id,county,provider_id,upper(trim(city)) city
                from providers join read_parquet(?) b on org='t'||replace(tin,'-','') where tin_type='ein')
                using(npi,provider_group_id,county,provider_id,city) limit 1""",
                    [str(path)],
                ).fetchall(),
                "Billing mismatch",
            )
            require(
                not q("""select 1 from supported anti join (
                 select provider_group_id,rate_group_id,billing_code code,round(negotiated_rate*100)::bigint cents,
                     service_codes,expiration_date::date expires
                 from rates join rate_providers using(rate_group_id)
                 where modifiers='' and negotiated_type='negotiated' and setting='both' and billing_class='professional'
                 and negotiation_arrangement='ffs' and expiration_date>='2027-01-01'
                 ) using(provider_group_id,rate_group_id,code,cents,service_codes,expires) limit 1""").fetchall(),
                "Missing terms",
            )
            require(
                not q("""with checked as (select plan_id,county,network,code,role,count(distinct provider_id) practices
                from supported join catalog using(plan_id,county) group by all)
                (from checked except all select * exclude(state) from units)
                union all (select * exclude(state) from units except all from checked) limit 1""").fetchall(),
                "Count drift",
            )
            print(
                tag,
                q("""select count(distinct plan_id),count(distinct (plan_id,county)),count(distinct (plan_id,county,code)),
                   count(distinct (plan_id,county,code)) filter(practices>=3),count(distinct(plan_id,county)) filter(code='99213'),
                   (select count(*) from supported) from units""").fetchone(),
                flush=True,
            )


if __name__ == "__main__":
    check(*map(Path, sys.argv[1:]))
