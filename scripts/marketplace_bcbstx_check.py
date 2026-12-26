"""Validate every Texas roster witness against the current candidate and source."""

import json
import sys
from pathlib import Path

import duckdb

from scripts.marketplace_bcbstx import PANELS
from scripts.marketplace_bcbstx_rates import cache
from scripts.marketplace_bcbstx_verify import ORG
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require


def check(out, identity, candidate, score):
    require(hashfile(identity) == ORG, "Private provider identity changed")
    for panel, (_, _, _, network, sha) in PANELS.items():
        proof = json.loads((out / (panel + "-evidence.json")).read_bytes())
        for name, h in proof["files"].items():
            require(hashfile(out / name) == h, "Proof drift")
        src = cache(panel)
        directory = Path(proof["directory"]) / "directory.parquet"
        require(hashfile(directory) == proof["directory_sha256"], "Directory drift")
        with duckdb.connect(
            config={
                "threads": 2,
                "memory_limit": "3GB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            q = d.execute
            for table in ["supported", "units", "catalog"]:
                d.read_parquet(out / (panel + "-" + table + ".parquet")).create_view(
                    table
                )
            for table in ["rates", "rate_providers", "providers", "held"]:
                d.read_parquet(src / (table + ".parquet")).create_view(table)
            q(
                """create temp table witness as select s.*,p.org,p.city from supported s join read_parquet(?) p using(county,provider_id)""",
                [str(identity)],
            )
            require(
                q(
                    "select (select count(*) from witness)=(select count(*) from supported)"
                ).fetchone()[0],
                "Missing identity",
            )
            checks = [
                (
                    """from witness w anti join (select * from read_parquet(?) where network=? and basis='negotiated' and sources=[?]
                   and snapshot=date '2026-11-16' and modifier='' and scope='single network') p
                   on w.county=p.county and w.provider_id=p.provider_id and w.code=p.code and w.role=p.role and p.cents=[w.cents]""",
                    [str(candidate / "TX/prices.parquet"), network, sha],
                ),
                (
                    """from witness w anti join read_parquet(?) p using(county,provider_id,city)""",
                    [str(candidate / "TX/providers.parquet")],
                ),
                ("""from witness w semi join held using(rate_group_id)""", []),
                (
                    """from witness w anti join rates r on w.rate_group_id=r.rate_group_id and w.code=r.billing_code and r.negotiated_type='negotiated'
                   and r.negotiation_arrangement='ffs' and r.billing_class='professional' and r.modifiers='' and r.setting='outpatient'
                   and w.service_codes=r.service_codes and w.expires=r.expiration_date::date and w.expires>=date '2027-01-01'
                   and abs(w.cents-r.negotiated_rate*100)<1e-7""",
                    [],
                ),
                (
                    """from witness anti join rate_providers using(rate_group_id,provider_group_id)""",
                    [],
                ),
                (
                    """from (select distinct npi,provider_group_id,org from witness) w anti join
                   (from providers where tin_type='ein') p on w.npi::varchar=p.npi and w.provider_group_id=p.provider_group_id
                   and w.org='t'||replace(p.tin,'-','')""",
                    [],
                ),
                (
                    """from witness w anti join (select npi,county,shard,as_of,city from read_parquet(?) d join
                    (select npi,postal,upper(trim(city)) city,county from read_parquet(?) where state='TX' and kind='1') using(npi,postal,city)
                    where d.panel=? and d.kind='INDIVIDUAL') m on w.npi::varchar=m.npi and w.county=m.county and w.shard=m.shard and w.as_of=m.as_of and w.city=m.city""",
                    [str(directory), str(REG / "registry.parquet"), panel],
                ),
                (
                    """from catalog anti join (from read_parquet(?) where state='TX' and candidate and evidence='network-name match')
                   using(network,county,plan_id)""",
                    [str(score / "measures.parquet")],
                ),
                (
                    """from units anti join (from read_parquet(?) where state='TX' and negotiated>0) using(network,county,code)""",
                    [str(score / "services.parquet")],
                ),
            ]
            for i, (sql, args) in enumerate(checks):
                require(not q(sql + " limit 1", args).fetchall(), f"{panel} check {i}")
            q("""create temp table independently_counted as select 'TX' as state,plan_id,county,network,code,role,count(distinct provider_id) practices
            from catalog join witness using(county) group by all""")
            require(
                not q("""(from independently_counted except all from units) union all
               (from units except all from independently_counted) limit 1""").fetchall(),
                "Counts drift",
            )
            print(
                panel,
                "validated",
                q("select count(*) from witness").fetchall(),
                flush=True,
            )


if __name__ == "__main__":
    check(*map(Path, sys.argv[1:]))
