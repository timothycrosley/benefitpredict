"""TX-only offline 282N attribution audit. No release or evidence mutations."""

import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts import marketplace_bcbstx_choices as bc
from scripts.broad_roster import ROLES
from scripts.marketplace_wellpoint_distance import PART
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def checked(db, name, path, pin):
    require(
        path.stat().st_size <= 10_000_000 and hashfile(path) == pin, "TX input drift"
    )
    db.read_parquet(str(path)).create_view(name, replace=True)


def inputs(db):
    q = db.execute
    panels = []
    catalogs = []
    for tag, (folder, pin) in bc.REPORTS.items():
        panel = bc.audit.META / f"{tag}-evidence.json"
        manifest = bc.audit.META.parent / folder / "manifest.json"
        require(
            hashfile(panel) == bc.audit.PANELS_SHA[tag] and hashfile(manifest) == pin,
            "Panel drift",
        )
        meta = json.loads(panel.read_bytes())
        report = json.loads(manifest.read_bytes())
        require(
            report["panel_hash"] == bc.audit.PANELS_SHA[tag]
            and report["network"] == meta["network"]
            and report["source_sha"] == bc.audit.PANELS[tag][-1],
            "Panel source drift",
        )
        checked(db, "idmap", bc.IDENTITY, meta["identity"])
        for table in ("supported", "catalog"):
            f = f"{tag}-{table}.parquet"
            checked(db, f"{tag}_{table}", bc.audit.META / f, meta["files"][f])
        checked(
            db,
            f"{tag}_removed",
            manifest.parent / "rejected.parquet",
            report["files"]["rejected.parquet"],
        )
        panels.append(f"""select '{tag}' panel,* from (
          select s.code,s.county,s.provider_id,s.npi::varchar npi,s.role,s.cents,s.service_codes,
           s.as_of::date directory_date,s.expires expiration_date,i.provider,i.city
          from {tag}_supported s join idmap i using(county,provider_id)
         ) a anti join {tag}_removed using({bc.KEY})""")
        catalogs.append(
            f"select '{tag}' panel,county,plan_id,network from {tag}_catalog"
        )
    q("create temp view base as " + " union all ".join(panels))
    q("create temp table plans as " + " union all ".join(catalogs))
    checked(db, "screen", PART / "TX/participation.parquet", bc.PARENT)


def run(db):
    inputs(db)
    q = db.execute
    q(
        "create temp table wanted as select distinct npi,county,upper(trim(city)) city from base"
    )
    q(
        """create temp table registry as
      select distinct npi,county,upper(trim(city)) city,tax
      from read_parquet(?) r semi join wanted w using(npi,county)
      where r.state='TX' and r.kind='1'""",
        [str(REG / "registry.parquet")],
    )
    require(
        not q(
            "from wanted anti join registry using(npi,county,city) limit 1"
        ).fetchall(),
        "Missing TX clinician",
    )
    q("create temp table prefixes(role varchar,prefix varchar)")
    db.executemany(
        "insert into prefixes values (?,?)",
        [(r, s) for r, values in ROLES.items() for s in values],
    )
    q("""create temp table affected as
        with tokens as (select npi,county,city,unnest(string_split(tax,' ')) token from registry)
        select npi,county,city,role from tokens join prefixes on starts_with(token,prefix)
        group by all having bool_and(starts_with(token,'282N'))""")
    q("""create temp table bad as select b.* from base b semi join affected a
         on a.npi=b.npi and a.county=b.county and a.city=upper(trim(b.city)) and a.role=b.role""")
    q(f"""create temp table exposed as
       with other as (from base anti join bad using(panel,county,npi,role,provider_id,code))
       select distinct panel,{bc.KEY} from bad anti join other using(panel,{bc.KEY})""")
    q("""create temp table affected_services as
       select distinct panel,network,county,plan_id,code from exposed join plans using(panel,county)""")
    q(f"""create temp table service_effects as
        select panel,network,plan_id,county,code,
          count(*) filter(where suspect) lost_links,
          count(*) filter(where not suspect and billing_class='professional') other_professional,
          count(*) filter(where not suspect) other_any
        from (select s.*,a.panel,(x.panel is not null and s.billing_class='professional') suspect
          from screen s join affected_services a using(network,plan_id,county,code)
          left join exposed x using(panel,{bc.KEY})) group by all""")
    require(
        q("select coalesce(sum(lost_links),0) from service_effects").fetchall()
        == q("select count(*) from exposed join plans using(panel,county)").fetchall(),
        "Mismatch in displayed witnesses",
    )
    report = {}
    for name, sql in {
        "witnesses": "select panel,count(*) witnesses,count(distinct npi) clinicians,count(distinct county) counties from base group by all",
        "affected_witnesses": "select panel,count(*) witnesses,count(distinct npi) clinicians,count(distinct county) counties from bad group by all",
        "effects": """select panel,sum(lost_links) links,count(*) affected_services,
           countif(other_professional=0) no_professional,countif(other_any=0) no_other_evidence,
           count(distinct(plan_id,county)) pairs,count(distinct(plan_id,county)) filter(where other_any=0) pairs_losing_services from service_effects group by all""",
        "roles": "select panel,role,count(*) links,count(distinct code) codes from exposed join plans using(panel,county) group by all",
        "uncovered": "select panel,county,code,count(*) affected_plans from service_effects where other_any=0 group by all",
    }.items():
        result = q(sql + " order by all")
        columns = [field[0] for field in result.description]
        report[name] = [dict(zip(columns, row)) for row in result.fetchall()]
    report["scope"] = (
        "BCBSTX existing post-conflict professional witnesses solely qualified by 282N at the selected site. No rematching, alternate denominator or current coverage claims."
    )
    report["input"] = bc.PARENT
    return report


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with (
        reservation(8_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "215MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as db,
    ):
        result = run(db)
        out = Path(
            tempfile.mkdtemp(
                prefix="tx-taxonomy-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        require(
            db.execute("select count(*) from exposed").fetchall()[0][0] < 50_000,
            "Unexpected review size",
        )
        db.table("exposed").write_parquet(
            str(out / "review.parquet"), compression="zstd"
        )
        result["review_sha256"] = hashfile(out / "review.parquet")
        (out / "audit.json").write_text(json.dumps(result, indent=2) + "\n")
        print(out, {k: v for k, v in result.items() if k != "uncovered"})


if __name__ == "__main__":
    main()
