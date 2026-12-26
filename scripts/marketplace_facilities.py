"""Independent 2027 hospital NPI, plan, county and address corroboration."""

import json
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from scripts.marketplace_discovery import DEST, records
from scripts.national_release import hashfile
from scripts.wa_storage import ROOT, data_directory, reservation

PATTERN = r"https://providermrf\.uhc\.com/api/stream/ui/ifp/providers/JSON_Providers_([A-Z]{2})IEX\.json"


def match(args):
    state, r, folder, report, out = args
    path = ROOT / "raw/parity20" / r["name"]
    if path.resolve().parent != ROOT / "raw/parity20" or hashfile(path) != r["sha256"]:
        raise ValueError("Directory checksum " + state)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "2GB", "max_temp_directory_size": "0GB"}
    ) as d:
        q = d.execute
        q(
            """create temp table roster as select distinct state,county,city,postal,unnest(npis) npi
            from read_parquet(?) where state=?""",
            [str(folder / "facilities.parquet"), state],
        )
        q(
            """create temp table directory as select npi,last_updated_on,addresses,plans
             from read_json(?,format='array',columns={npi:'VARCHAR',type:'VARCHAR',
           last_updated_on:'DATE',addresses:'STRUCT(state VARCHAR,city VARCHAR,zip VARCHAR)[]',
           plans:'STRUCT(plan_id VARCHAR,plan_id_type VARCHAR,years INTEGER[],network_tier VARCHAR)[]'})
         semi join roster using(npi) where type='FACILITY'
         and last_updated_on between '2025-12-25' and '2026-12-25'""",
            [str(path)],
        )
        q("""create temp table matched as select distinct state,county,postal,npi,p.plan_id,
         last_updated_on,p.network_tier as tier
         from directory d join roster r using(npi)
         cross join unnest(d.plans) t(p)
         where p.plan_id_type='HIOS-PLAN-ID' and list_contains(p.years,2027)
         and exists(select 1 from unnest(d.addresses) u(a) where a.state=r.state
           and left(a.zip,5)=r.postal and upper(trim(a.city))=upper(trim(r.city)))""")
        q(
            """create temp table evidence as select distinct m.*,f.sha,f.code,f.cents,f.route,
             o.network,o.evidence,o.network=f.route as routed,b.code is not null as basket_unit,
             ? as directory_sha
             from matched m join (select *,unnest(npis) as npi from read_parquet(?)) f
             using(state,county,npi,postal)
             join read_parquet(?) o using(state,county,plan_id)
             left join read_parquet(?) b on b.code=f.code where o.candidate""",
            [
                r["sha256"],
                str(folder / "facilities.parquet"),
                str(report / "measures.parquet"),
                str(report / "basket.parquet"),
            ],
        )
        target = out / (state + ".parquet")
        q(
            "copy (from evidence order by county,plan_id,npi,code,cents,tier,last_updated_on) to ? (compression zstd)",
            [str(target)],
        )
        result = q("""select count(distinct npi),count(distinct plan_id),count(distinct (county,plan_id)),
        count(distinct (county,plan_id)) filter(routed),count(distinct (county,plan_id)) filter(routed and basket_unit)
        from evidence""").fetchone()
        print(state, result, flush=True)
        return state, {
            "directory": r["source"],
            "sha256": r["sha256"],
            "file": hashfile(target),
            "counts": result,
        }


def run(build, report, folder):
    with reservation(1_000_000_000):
        if (
            hashfile(folder / "facilities.parquet")
            != json.loads((folder / "audit.json").read_bytes())["files"][
                "facilities.parquet"
            ]
        ):
            raise ValueError("Facility evidence changed")
        out = Path(
            tempfile.mkdtemp(prefix="facility-directory-", dir=data_directory(DEST))
        )
        print(out, flush=True)
        jobs = []
        for r in records(build / "parity20/manifest.csv"):
            m = re.fullmatch(PATTERN, r["source"])
            if m and r["check"] == "ok":
                jobs.append((m[1], r, folder, report, out))
        if len(jobs) != len({j[0] for j in jobs}):
            raise ValueError("Duplicate directory")
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = dict(pool.map(match, jobs))
        (out / "audit.json").write_text(json.dumps(results, indent=2))
        print([sum(row["counts"][i] for row in results.values()) for i in range(5)])


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
