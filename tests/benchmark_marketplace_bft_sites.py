"""Private TX MyBlue office site evidence. No participation or service claims."""

import json
import tempfile
from contextlib import ExitStack
from pathlib import Path

import duckdb

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation
from tests import benchmark_marketplace_bft_parity as prior

bc = prior.bc


def setup(d):
    dac = bc.load(bc.PROJECTED)
    require(
        dac["source"] == bc.DAC_SHA and dac["panels"] == bc.PANELS_SHA,
        "DAC projection drift",
    )
    d.execute(
        "create temp table dac(npi varchar,practice varchar,postal varchar,city varchar,address varchar)"
    )
    d.executemany("insert into dac values(?,?,?,?,?)", dac["rows"])
    d.execute("""create temp table sites as
      select distinct npi,city,postal,address,shard,as_of,count(distinct (city,postal,address)) over(partition by npi) site_count
      from directory where panel='BFT' and kind='INDIVIDUAL' and as_of=date '2026-12-07'""")
    d.execute("""create temp table outcomes_all(code varchar,county varchar,provider_id integer,cents bigint,npi varchar,
      provider varchar,registry_city varchar,registry_zip varchar,city varchar,postal varchar,address varchar,shard varchar,site_count bigint,
      provider_group_id bigint,rate_group_id bigint,expiry date,places varchar,clean_bill boolean,
      clean_person boolean,practice_match boolean,display_unique boolean,known_practice boolean,dac_match boolean)""")


def screen(d, code):
    q = d.execute
    prior.compare(d, code)
    q("create temp table prefixes(prefix varchar)")
    d.executemany(
        "insert into prefixes values (?)", [(p,) for p in prior.ROLES["primary"]]
    )
    q("""create temp table qualified as
         select distinct npi,county,kind,postal,upper(trim(city)) city,true role_match from
        (select npi,county,kind,postal,city,unnest(string_split(tax,' ')) token
         from registry semi join release_rows using(county) where state='TX' and kind='1' and regexp_full_match(npi,'1[0-9]{9}'))
        join prefixes on starts_with(token,prefix) where not starts_with(token,'282N')""")
    # Every eligible member of the released billing organization, before filtering by address.
    q("""create temp table options as
       with m as (select r.*,i.org,i.provider,upper(trim(i.city)) city,cardinality_key=1 display_unique
        from release_rows r join (select *,count(*) over(partition by county,provider,city) cardinality_key from idmap) i using(county,provider_id)
        anti join anchor using(county,provider_id,code,role,cents) where scoped)
       select distinct m.*,p.npi,p.rate_group_id,p.provider_group_id,p.expiry,p.places,r.postal registry_zip
       from m join peers p using(org) join qualified r using(npi,county,city)
       where p.clean and p.amount=m.cents and r.role_match and r.kind='1'
         and exists(select 1 from sites s where s.npi=p.npi)
         and not exists(select 1 from sites s where s.npi=p.npi and s.postal=r.postal and s.city=r.city)""")
    # Look across every active group for the NPI, not just the matching EIN.
    q("""create temp table provider_refs as
       select distinct provider_group_id,npi,business_name,case when tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')
             then 't'||replace(tin,'-','') end org
       from providers semi join links using(provider_group_id)
       semi join options using(npi)""")
    q("""create temp table candidates as with all_person as (
         select npi,count(distinct org)=1 and bool_and(org is not null and clean) and min(amount)=max(amount) clean_person
         from provider_refs join links using(provider_group_id) join terms using(rate_group_id) group by npi),
       all_bill as (select org,min(amount)=max(amount) and bool_and(clean) clean_bill from peers group by org),
       names as (select npi,provider_group_id,org,min(regexp_replace(upper(business_name),'[^A-Z0-9]','','g')) practice,
           count(distinct business_name)=1 and bool_and(business_name is not null) clear_name from provider_refs group by all)
       select distinct a.code,a.county,a.provider_id,a.cents,a.npi,a.provider,a.city registry_city,a.registry_zip,
         s.city,s.postal,s.address,s.shard,s.site_count,a.provider_group_id,a.rate_group_id,a.expiry,a.places,
         b.clean_bill,p.clean_person,coalesce(clear_name and n.practice<>'' and n.practice=regexp_replace(upper(a.provider),'[^A-Z0-9]','','g'),false) practice_match,
         a.display_unique,
         exists(select 1 from dac x where x.npi=a.npi and x.practice=n.practice) known_practice,
         exists(select 1 from dac x where x.npi=a.npi and x.practice=n.practice and s.city=x.city and s.postal=x.postal and s.address=x.address) dac_match
       from options a join all_person p using(npi) join all_bill b using(org) join names n using(npi,provider_group_id,org) join sites s using(npi)""")


def main():
    with (
        reservation(8_000_000) as root,
        ExitStack() as stack,
        duckdb.connect(config=prior.CONFIG) as d,
    ):
        size = prior.inputs(d, stack)
        setup(d)
        result = {
            "read_bytes": size,
            "scope": "Historical BFT office mismatches, no geographic reassignment, visit, appointment or price credit. Cached DAC only covers previous supported NPIs.",
            "credit": 0,
            "script": hashfile(Path(__file__)),
            "parent": hashfile(Path(prior.__file__)),
            "dac": bc.PROJECTED[1],
        }
        for code in prior.CODES:
            d.execute("begin transaction")
            screen(d, code)
            rows = d.execute("from candidates order by all").fetchall()
            d.execute("rollback")
            require(len(rows) < 30000, "Projection ceiling")
            print(code, len(rows), flush=True)
            if rows:
                d.execute(
                    "insert into outcomes_all select "
                    + ",".join(["unnest(?)"] * len(rows[0])),
                    list(zip(*rows, strict=True)),
                )
        q = d.execute
        q("""create temp view scoped as select *,
            clean_person and clean_bill and practice_match and display_unique as clear_identity,
            city=registry_city same_city, postal=registry_zip same_zip
            from outcomes_all""")
        summary = {}
        for key, condition in [
            ("all", "true"),
            ("same_city", "same_city"),
            ("same_zip", "same_zip"),
            ("same_city_or_zip", "same_city or same_zip"),
            ("neither", "not same_city and not same_zip"),
            ("person", "clean_person"),
            ("person_and_bill", "clean_person and clean_bill"),
            ("practice", "clean_person and clean_bill and practice_match"),
            ("strict", "clear_identity"),
            ("strict_one_site", "clear_identity and site_count=1"),
            (
                "strict_one_site_same_city",
                "clear_identity and site_count=1 and same_city",
            ),
            ("known_practice", "clear_identity and known_practice"),
            ("cached_dac_match", "clear_identity and dac_match"),
            ("cached_dac_single", "clear_identity and dac_match and site_count=1"),
        ]:
            summary[key] = (
                q(f"""select code,count(distinct npi),count(distinct (county,provider_id)),count(distinct(county,provider_id,plan_id))
                from scoped join catalog using(county) where {condition} group by code order by code""").fetchall()
            )
        result["code_npis_practices_links"] = summary
        require(
            [r[2:] for r in summary["all"] if r[0] == "99213"] == [(1285, 8817)],
            "Address population drift",
        )
        result["target_npis"] = (
            q("""select count(distinct npi), count(distinct npi) filter(where site_count=1),
           count(distinct npi) filter(where site_count=1 and same_city) from scoped where clear_identity""").fetchone()
        )
        folder = Path(
            tempfile.mkdtemp(
                prefix="bft-sites-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        dst = folder / "targets.parquet"
        q(
            """copy (from scoped where clear_identity order by all) to ? (format parquet,compression zstd)""",
            [str(dst)],
        )
        result["targets_sha"] = hashfile(dst)
        report = folder / "report.json"
        report.write_text(json.dumps(result, indent=2))
        print(report, hashfile(report), result)


if __name__ == "__main__":
    main()
