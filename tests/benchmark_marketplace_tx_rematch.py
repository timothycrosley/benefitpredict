"""TX bounded rematch, no original or candidate mutations."""

import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts import marketplace_bcbstx_verify as tx
from scripts.broad_roster import ROLES
from scripts.marketplace_bcbstx_choices import KEY, REPORTS, audit
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation
from tests.benchmark_marketplace_hospital_taxonomy import checked, inputs

PIN = "0617179ef02df34a5d6bc1c9420c4dbff674f58b7d1ebc4a6a4c3321a1386a70"


def common(db, root, tag):
    inputs(db)
    q = db.execute
    checked(
        db,
        "review",
        root
        / "reports/national-coordination/integration/tx-taxonomy-92jxtwmt/review.parquet",
        PIN,
    )
    q(
        f"""create temp table suspect as select b.*,i.org from base b join (select county,provider_id,org from idmap) i using(county,provider_id)
     semi join review using(panel,{KEY}) where b.panel=?""",
        [tag],
    )
    q(
        "create temp table practices as select distinct county,provider_id,org,upper(trim(city)) city from suspect"
    )
    q("create temp table prefixes(role varchar,prefix varchar)")
    db.executemany(
        "insert into prefixes values (?,?)",
        [(r, s) for r, v in ROLES.items() for s in v],
    )
    meta = json.loads((audit.META / f"{tag}-evidence.json").read_bytes())
    src = Path(meta["source"])
    proof = json.loads((src / "evidence.json").read_bytes())
    require(
        src.name == proof["inputs"]["digest"] == audit.PANELS[tag][-1], "Source drift"
    )
    for t in ["held", "rates"]:
        checked(db, t, src / f"{t}.parquet", proof["hashes"][f"{t}.parquet"])
    tx.terms(db)
    return meta, src


def project(db, tag, folder, meta, src):
    q = db.execute
    checked(
        db,
        "directory",
        Path(meta["directory"]) / "directory.parquet",
        meta["directory_sha256"],
    )
    q(
        """create temp table localreg as select distinct r.npi,r.county,r.tax,r.kind,
        upper(trim(r.city)) city,dir.as_of,dir.shard from read_parquet(?) r left join (
            select npi,city,postal,as_of,shard from directory where panel=? and kind='INDIVIDUAL'
            qualify row_number() over(partition by npi,city,postal order by as_of desc,shard)=1
          ) dir on r.npi=dir.npi and r.postal=dir.postal and upper(trim(r.city))=dir.city
        semi join practices using(county) where r.state='TX' and regexp_full_match(r.npi,'1[0-9]{9}')""",
        [str(REG / "registry.parquet"), tag],
    )
    q("""create temp table role_tax as with tokens as (
        select kind,tax,unnest(string_split(tax,' ')) token from (select distinct kind,tax from localreg))
        select kind,tax,role,bool_or(kind='2' or not starts_with(token,'282N')) valid
        from tokens join prefixes on starts_with(token,prefix) group by all""")
    q("""create temp table possible as select distinct r.npi,s.org from localreg r
        join role_tax t using(kind,tax) join (select distinct county,upper(trim(city)) city,role,org from suspect) s using(county,city,role)
        where r.kind='1' and as_of is not null and t.valid""")
    providers = src / "providers.parquet"
    refs = src / "rate_providers.parquet"
    require(
        providers.stat().st_size <= 730_000_000 and refs.stat().st_size <= 36_000_000,
        "Unexpected input size",
    )
    q(
        """create temp table gids as select distinct provider_group_id from read_parquet(?)
        where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}') and 't'||replace(tin,'-','') in (select org from practices)""",
        [str(providers)],
    )
    q(
        """create temp table links as select provider_group_id::bigint provider_group_id,rate_group_id::bigint rate_group_id
        from read_parquet(?) semi join gids using(provider_group_id)""",
        [str(refs)],
    )
    q(
        """create temp table active as select distinct provider_group_id from links semi join applicable using(rate_group_id)"""
    )
    print(tag, "active", q("select count(*) from active").fetchall(), flush=True)
    q(
        """create temp table members as with picked as (
        select provider_group_id::bigint provider_group_id,npi,'t'||replace(tin,'-','') org
        from read_parquet(?) semi join gids using(provider_group_id)
        where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')
          and regexp_full_match(npi,'1[0-9]{9}') and 't'||replace(tin,'-','') in (select org from practices))
        select distinct a.org,a.npi,if(p.npi is null,NULL,a.provider_group_id) provider_group_id,
           g.provider_group_id is not null in_roster from picked a
        left join active g using(provider_group_id) left join possible p using(npi,org)
        where g.provider_group_id is not null or p.npi is not null""",
        [str(providers)],
    )
    q("""create temp table roster as select distinct m.org,m.npi,p.county,p.provider_id,r.tax,r.kind,r.as_of,r.shard,
           r.city=p.city city_match from (select distinct org,npi from members where in_roster) m
           join localreg r using(npi) join practices p using(county,org)""")
    q(
        """create temp table roles as select t.* from role_tax t semi join roster using(kind,tax)"""
    )
    q(
        """create temp table relevant as select l.* from links l semi join members using(provider_group_id)"""
    )
    for table in ["members", "roster", "roles", "relevant"]:
        print(tag, table, q(f"select count(*) from {table}").fetchall(), flush=True)
        require(
            q(f"select count(*) from {table}").fetchall()[0][0] < 3_000_000,
            "Oversize projection",
        )
        db.table(table).write_parquet(
            str(folder / f"{tag}-{table}.parquet"), compression="zstd"
        )
    for table in ["links", "active", "gids", "localreg", "possible", "role_tax"]:
        q("drop table " + table)


CONFIG = {
    "threads": 1,
    "memory_limit": "225MB",
    "max_temp_directory_size": "0GB",
    "preserve_insertion_order": False,
}


def summarize(db, tag, dest):
    q = db.execute
    q("""create temp table checks as
        with all_members as (select *,count(*) over(partition by county,provider_id) size from roster)
        select *,count(*) over w prior_hits,countif(valid) over w revised_hits
        from all_members join roles using(kind,tax)
        window w as(partition by county,provider_id,role)""")
    q("""create temp table qualified as
       select *,prior_hits>=3 or (role not in ('imaging','mammo') and prior_hits>=size*0.2) prior_ok,
         revised_hits>=3 or (role not in ('imaging','mammo') and revised_hits>=size*0.2) revised_ok
       from checks where kind='1' and city_match and as_of is not null""")
    q(
        """create temp table current_practices as
     select b.*,p.org from base b join (select county,provider_id,org from practices) p using(county,provider_id)
     where b.panel=?""",
        [tag],
    )
    require(
        not q("""from current_practices anti join (from qualified where prior_ok)
        using(county,provider_id,npi,role) limit 1""").fetchall(),
        "Prior roster mismatch",
    )
    q("""create temp table lost as
     from current_practices anti join (from qualified where revised_ok and valid)
     using(county,provider_id,npi,role)""")
    require(
        not q(
            "from suspect anti join lost using(county,provider_id,npi,role,code) limit 1"
        ).fetchall(),
        "Not all exposed",
    )
    q("""create temp table candidates as
     select distinct l.* exclude(npi),w.npi,w.revised_ok,r.provider_group_id,r.rate_group_id
     from lost l join qualified w using(org,county,provider_id,role)
     join members m on w.org=m.org and w.npi=m.npi
     join relevant r on r.provider_group_id=m.provider_group_id
     join applicable a on a.rate_group_id=r.rate_group_id and a.code=l.code and a.role=l.role
       and l.cents=a.cents and l.service_codes=a.service_codes and l.expiration_date=a.expires
     where w.valid and w.as_of::date=l.directory_date""")
    q(
        "create temp table allowed(code varchar,role varchar,service_codes varchar,scope varchar[])"
    )
    values = [
        (c, r, p, audit.role_pos(c, r, p))
        for c, r, p in q("select distinct code,role,service_codes from lost").fetchall()
    ]
    if values:
        db.executemany("insert into allowed values(?,?,?,?)", values)
    q("""create temp table peers as select distinct m.npi,m.org,t.billing_code code,t.service_codes places,
         t.negotiated_rate amount,t.negotiated_type basis,t.negotiation_arrangement arrangement
         from members m join relevant using(provider_group_id) join rates t using(rate_group_id)
         where billing_class='professional' and setting in ('both','outpatient') and modifiers=''
         and coalesce(try_cast(expiration_date as date)>=date '2027-01-01',true)""")
    q("""create temp table survivors as select distinct c.* from candidates c join allowed using(code,role,service_codes)
        anti join peers p on c.org=p.org and c.npi=p.npi and c.code=p.code and
        (coalesce(p.places,'') in ('','CSTM-00','00') or list_has_any(scope,string_split(p.places,',')))
        and not coalesce(p.basis='negotiated' and p.arrangement='ffs' and abs(p.amount*100-c.cents)<1e-7,false)
        where revised_ok""")
    q(
        f"""create temp table deltas as
      with original as (from base where panel=?),
        other as (from original anti join lost using(county,provider_id,npi,role,code))
      select distinct {KEY} from lost anti join other using({KEY})""",
        [tag],
    )
    stats = {}
    for t in ["suspect", "lost", "candidates", "survivors"]:
        stats[t] = q(
            f"select count(*),count(distinct ({KEY})),count(distinct npi) from {t}"
        ).fetchall()[0]
    stats["threshold"] = q(
        """select count(*),countif(revised_ok),countif(valid) from lost join qualified using(county,provider_id,role,npi)"""
    ).fetchall()[0]
    stats["candidate_threshold"] = q(
        "select count(*) from candidates where revised_ok"
    ).fetchall()[0][0]
    for stage, t in [
        ("original_flags", "suspect"),
        ("all_holds", "deltas"),
        ("alternative_ceiling", f"(from deltas anti join survivors using({KEY}))"),
    ]:
        q(
            f"""create or replace temp table impacts as with affected as (select distinct {KEY},true flag from {t})
         select s.plan_id,s.county,s.code,countif(coalesce(flag,false) and billing_class='professional') losses,
          count(*)-countif(coalesce(flag,false) and billing_class='professional') remaining
         from screen s left join affected using({KEY}) where network=? and source_sha=? group by all""",
            list(audit.PANELS[tag][-2:]),
        )
        require(
            not q(
                "from impacts where losses is null or remaining is null limit 1"
            ).fetchall(),
            "Unknown surviving count",
        )
        stats[stage] = (
            q("""with pairs as (select plan_id,county,sum(losses) links,countif(losses>0) affected,
         countif(remaining=0) gaps,countif(remaining>0) kept from impacts group by all)
         select sum(links),sum(affected),sum(gaps),countif(affected>0),countif(gaps>0),countif(kept=0)
         from pairs""").fetchall()[0]
        )
    q(
        f"""create temp table network_impacts as with affected_keys as (
        select distinct {KEY},true flag from deltas),
        affected_pairs as (select distinct plan_id,county from impacts where losses>0)
        select s.plan_id,s.county,s.code,count(*)-countif(coalesce(flag,false) and billing_class='professional' and network=? and source_sha=?) remaining
        from screen s semi join affected_pairs using(plan_id,county) left join affected_keys using({KEY}) group by all""",
        list(audit.PANELS[tag][-2:]),
    )
    require(
        not q("from network_impacts where remaining is null limit 1").fetchall(),
        "Unknown network count",
    )
    stats["county_checks"] = q(
        "select county,count(*),min(kept),max(kept) from (select county,plan_id,countif(remaining>0) kept from network_impacts where county in ('48253','48485') group by all) group by all order by all"
    ).fetchall()
    q("""create temp table uncovered as select plan_id,county,code,
      max(remaining) over(partition by plan_id,county)=0 all_lost from network_impacts qualify remaining=0""")
    stats["full_snapshot"] = q(
        "select count(*),count(distinct(plan_id,county)),count(distinct(plan_id,county)) filter(where all_lost) from uncovered"
    ).fetchall()[0]
    stats["all_lost_counties"] = q(
        "select county,count(distinct plan_id) from uncovered where all_lost group by all order by all"
    ).fetchall()
    q(f"""create temp table extra as from deltas anti join suspect using({KEY})""")
    stats["additional"] = q(
        "select county,role,count(*) from extra group by all order by all"
    ).fetchall()
    stats["pins"] = {}
    for table in ("deltas", "survivors", "uncovered", "extra"):
        path = dest / f"{tag}-{table}.parquet"
        db.table(table).write_parquet(str(path), compression="zstd")
        stats["pins"][table] = hashfile(path)
    print(tag, stats, flush=True)
    return stats


def replay(folder):
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(5_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="tx-denominator-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        print(out, flush=True)
        result = {
            "projection": str(folder),
            "correction": "Use false for absent left-join hold flags to count unaffected services. Supersedes tx-denominator-13hivum5.",
            "counts": [
                "lost_links",
                "affected_services",
                "lost_services",
                "affected_pairs",
                "pairs_losing_services",
                "pairs_losing_all",
            ],
            "scope": "Only practices with flagged TX witnesses, no new site evidence. Alternate clinician ceiling on retained same terms and scope, other EINs untested.",
        }
        for tag in REPORTS:
            with duckdb.connect(config=CONFIG) as db:
                common(db, root, tag)
                for t in ["members", "roster", "roles", "relevant"]:
                    db.read_parquet(str(folder / f"{tag}-{t}.parquet")).create_view(t)
                result[tag] = summarize(db, tag, out)
        (out / "audit.json").write_text(json.dumps(result, indent=2) + "\n")


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(120_000_000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="tx-rematch-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        print(folder, flush=True)
        for tag in REPORTS:
            with duckdb.connect(config=CONFIG) as db:
                project(db, tag, folder, *common(db, root, tag))
    replay(folder)


if __name__ == "__main__":
    main()
