"""Private BFT primary parity, one projected read per retained artifact. No admissions."""

import hashlib
import json
import os
import tempfile
from contextlib import ExitStack
from pathlib import Path

import duckdb

from scripts import marketplace_bcbstx_distance as bc
from scripts import marketplace_tx_taxonomy_hold as hold
from scripts.broad_roster import ROLES, wa
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation
from tests.benchmark_marketplace_production import BROAD

NET, SHA = bc.PANELS["BFT"][-2:]
KEY = bc.choices.KEY
SNAP = "52ef1e3ba1ef87c90ac1192b001448ea0595f94bbc0ada665bdf76c3033c1002"
TERMS = "507a040201751360bcdde4b1feec17c599fa151306b3f68122503bac45184c5c"
REGISTRY = "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a"
CODES = ("99213", "99202", "99203", "99205", "99212", "99215")
CONFIG = {
    "threads": 1,
    "memory_limit": "290MB",
    "max_temp_directory_size": "0GB",
    "temp_directory": "",
    "preserve_insertion_order": False,
}


def inputs(d, stack):
    def meta(path, pin):
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == pin, "Receipt drift")
        return json.loads(data)

    size = 0

    def view(name, path, pin):
        nonlocal size
        size += path.stat().st_size
        require(size < 280_000_000, "Read ceiling")
        fd = os.memfd_create(name)
        stack.callback(os.close, fd)
        digest = hashlib.sha256()
        with path.open("rb") as f:
            while chunk := f.read(256 * 1024):
                digest.update(chunk)
                require(os.write(fd, chunk) == len(chunk), "Short copy")
        require(digest.hexdigest() == pin, "Input drift " + name)
        d.read_parquet(f"/proc/self/fd/{fd}").create_view(name)

    pub = meta(BROAD / "public/TX/snapshot.json", SNAP)
    e = meta(bc.META / "BFT-evidence.json", bc.PANELS_SHA["BFT"])
    src = Path(e["source"])
    evidence = meta(src / "evidence.json", TERMS)
    holdinfo = meta(hold.AUDIT / "audit.json", hold.PIN)["BFT"]
    folder, pin = bc.choices.REPORTS["BFT"]
    report = bc.META.parent / folder
    previous = meta(report / "manifest.json", pin)
    require(
        e["network"] == previous["network"] == NET
        and src.name == previous["source_sha"] == evidence["inputs"]["digest"] == SHA,
        "Route",
    )
    require(
        all(pub["sha256"][k] == v for k, v in e["release"].items()), "Publication drift"
    )
    for name in ["prices", "providers", "plans"]:
        f = name + ".parquet"
        view("pub_" + name, BROAD / "release/TX" / f, e["release"][f])
    for name in ["supported", "catalog"]:
        f = "BFT-" + name + ".parquet"
        view(name, bc.META / f, e["files"][f])
    for name in ["providers", "rate_providers", "rates", "held"]:
        f = name + ".parquet"
        view(name, src / f, evidence["hashes"][f])
    view("idmap", bc.choices.IDENTITY, e["identity"])
    view("screen", bc.PART / "TX/participation.parquet", bc.choices.PARENT)
    view("flags", hold.AUDIT / "BFT-deltas.parquet", holdinfo["pins"]["deltas"])
    view("rejected", report / "rejected.parquet", previous["files"]["rejected.parquet"])
    view("directory", Path(e["directory"]) / "directory.parquet", e["directory_sha256"])
    view("registry", REG / "registry.parquet", REGISTRY)
    return size


def compare(d, code):
    require(
        code in CODES and wa.rules("CPT", code) == [("primary", "", ("11",))],
        "Changed role",
    )
    q = d.execute
    require(
        not q("""(from pub_providers except all select * exclude(org) from idmap)
    union all (select * exclude(org) from idmap except all from pub_providers) limit 1""").fetchone(),
        "Identity drift",
    )
    require(
        not q(
            """from catalog anti join (from pub_plans where year=2027) using(plan_id,network,county) limit 1"""
        ).fetchone(),
        "Catalog drift",
    )
    q(
        """create temp table release_rows as select county,provider_id,code,role,cents[1] cents,
      (scope='single network' and sources=[?] and len(cents)=1 and cents[1]>0 and modifier=''
      and snapshot=date '2026-11-16') scoped
      from pub_prices semi join catalog using(network,county)
      where code=? and network=? and basis='negotiated'""",
        [SHA, code, NET],
    )
    q(
        f"""create temp table candidate as select plan_id,{KEY} from screen
      where network=? and source_sha=? and code=? and state='TX' and year=2027
      and basis='negotiated' and disclosure_level='product' and modifier='' and billing_class='professional'
      and setting='outpatient' and snapshot=date '2026-11-16' and directory_date=date '2026-12-07'
      and expiration_date>=date '2027-01-01' and cents>0""",
        [NET, SHA, code],
    )
    q(
        """create temp table anchor as
        select s.*,i.provider,i.city,i.org,s.as_of::date directory_date,s.expires expiration_date,
        count(*) over(partition by s.county,i.provider,i.city,s.role,s.cents,s.service_codes,s.as_of,s.expires) label_count
        from supported s join idmap i using(county,provider_id)
        where s.code=?""",
        [code],
    )
    require(
        not q("""from anchor anti join (from release_rows where scoped)
        using(county,provider_id,code,role,cents) limit 1""").fetchone(),
        "Off-release anchor",
    )
    q("""create temp table offices as select distinct npi::varchar npi,shard,as_of,city,postal from directory
        where panel='BFT' and kind='INDIVIDUAL' and as_of=date '2026-12-07'""")
    q(
        """create temp table terms as with r as (
      select *,count(*) over(partition by rate_group_id) copies from rates)
      select rate_group_id,round(negotiated_rate*100)::bigint amount,
        expiration_date::date expiry, service_codes places,
        copies=1 and rate_group_id not in (select rate_group_id from held)
        and abs(round(negotiated_rate*100)-negotiated_rate*100)<1e-7 as clean
      from r where billing_code=? and billing_code_type in ('CPT','HCPCS')
        and billing_class='professional' and setting='outpatient' and negotiation_arrangement='ffs'
        and negotiated_type='negotiated' and modifiers='' and negotiated_rate>0 and isfinite(negotiated_rate)
        and try_cast(expiration_date as date)>=date '2027-01-01'
        and list_contains(string_split(service_codes,','),'11')""",
        [code],
    )
    q("""create temp table links as select distinct rate_group_id,provider_group_id
       from rate_providers semi join terms using(rate_group_id)""")
    q(
        """create temp table target_bills as select distinct org from release_rows join idmap using(county,provider_id) where scoped"""
    )
    q("""create temp table members as with m as (
       select provider_group_id,npi,case when tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')
             then 't'||replace(tin,'-','') end org
       from providers semi join links using(provider_group_id))
       select distinct * from m where npi in (select npi::varchar from anchor) or org in (select org from target_bills)""")
    q("""create temp table peers as select m.*,t.* from members m join links using(provider_group_id)
        join terms t using(rate_group_id)""")
    q("""create temp table checked as with rates_by_person as (
        select npi,min(amount) lo,max(amount) hi,bool_and(clean and org is not null) clear_terms,
        count(distinct org) billers from peers group by all),
        rates_by_bill as (select org,min(amount) blo,max(amount) bhi,bool_and(clean) clear_bill from peers group by all),
        actual as (select distinct npi,org,provider_group_id,rate_group_id,amount cents,places service_codes,expiry expires,true as ok
          from peers where clean)
        select a.*,coalesce(ok,false) exact_term,lo<>hi npi_conflict,blo<>bhi bill_conflict,
            billers>1 multi_bill,clear_terms and clear_bill complete,
            exists(select 1 from offices o where o.npi=a.npi::varchar and o.shard=a.shard and o.city=upper(trim(a.city))) has_site
        from anchor a left join actual x on a.npi::varchar=x.npi and a.org=x.org and a.provider_group_id=x.provider_group_id
        and a.rate_group_id=x.rate_group_id and a.expires=x.expires and a.service_codes=x.service_codes and a.cents=x.cents
        left join rates_by_person p on p.npi=a.npi::varchar left join rates_by_bill b on b.org=a.org""")
    q(f"""create temp table audit as with joined as (
       select *,true as anchor_present from checked)
       select j.*,r.held as rejected,f.held as taxonomy from joined j
       left join (select distinct {KEY},true as held from rejected) r using({KEY})
       left join (select distinct {KEY},true as held from flags) f using({KEY})""")
    q(f"""create temp table both_sides as
       select 'production' population,p.plan_id,p.county,p.code,p.role,p.cents,p.provider_id,a.* exclude(county,code,role,cents,provider_id)
       from (select r.*,c.plan_id from release_rows r join catalog c using(county) where scoped) p
       left join audit a on p.county=a.county and p.provider_id=a.provider_id and p.role=a.role and p.code=a.code and p.cents=a.cents
       union all by name
       select 'candidate' population,c.plan_id,c.county,c.code,c.role,c.cents,a.provider_id,
              a.* exclude(county,code,role,cents,provider_id)
       from candidate c left join (from audit qualify row_number() over(partition by {KEY} order by provider_id)=1) a using({KEY})""")
    q("""create temp table outcomes as select *,case
       when anchor_present is not true then 'no retained witness'
       when label_count<>1 then 'ambiguous display'
       when rejected then 'prior overlap rejection'
       when taxonomy then 'taxonomy hold'
       when role<>'primary' or not has_site then 'directory or role'
       when not exact_term then 'missing exact term'
       when complete is not true then 'unresolved related term'
       when npi_conflict then 'other amount on NPI'
       when multi_bill then 'multiple billers'
       when bill_conflict then 'other amount on bill'
       else 'compatible' end reason from both_sides""")
    counts = q("""select population,reason,count(*),count(distinct(plan_id,county)),count(distinct(county,provider_id,role,cents))
      from outcomes group by all order by all""").fetchall()
    ok = "select plan_id,county,code,provider_id,role,cents from outcomes where reason='compatible' and population="
    difference = q(
        f"""select count(*) from (({ok}'production' except all {ok}'candidate') union all ({ok}'candidate' except all {ok}'production'))"""
    ).fetchone()[0]
    n = q("select count(*) from candidate").fetchone()[0]
    require(
        n == sum(x[2] for x in counts if x[0] == "candidate"),
        "Candidate multiplication",
    )
    return {
        "population_reason_links_pairs_practices": counts,
        "release_rows_scoped": q(
            "select count(*),countif(scoped) from release_rows"
        ).fetchone(),
        "anchor_exact_site_npi_conflict_bill_conflict_multibill": q("""select count(*),countif(exact_term),countif(has_site),
       countif(npi_conflict),countif(bill_conflict),countif(multi_bill) from checked""").fetchone(),
        "symmetric_difference": difference,
    }


def gaps(d):
    """Compare the published median with the original office options, preserving both."""
    q = d.execute
    q("""create temp table missing as
       select r.*,i.org,upper(trim(i.city)) city
       from release_rows r join idmap i using(county,provider_id)
       anti join anchor using(county,provider_id,code,role,cents) where scoped""")
    q("""create temp table reg as
       select distinct npi,county,kind,tax,postal,upper(trim(city)) city
       from registry semi join missing using(county)
       where state='TX' and regexp_full_match(npi,'1[0-9]{9}')""")
    q("create temp table prefixes(prefix varchar)")
    d.executemany("insert into prefixes values (?)", [(p,) for p in ROLES["primary"]])
    q("""create temp table qualified as
      with codes as (select kind,tax,unnest(string_split(tax,' ')) token from (select distinct kind,tax from reg)),
        hits as (select distinct kind,tax from codes join prefixes on starts_with(token,prefix)
          where kind='2' or not starts_with(token,'282N'))
      select r.*,h.kind is not null role_match from reg r left join hits h using(kind,tax)""")
    q("""create temp table gap_features as with candidates as (
       select m.county,m.provider_id,m.cents,p.amount,
        case when p.amount<>m.cents then 1 when p.clean is not true then 2
        when r.npi is null then 3 when r.kind<>'1' or not r.role_match then 4
        when r.city is distinct from m.city then 5 when o.npi is null then 6
        when r.city is distinct from o.city or r.postal is distinct from o.postal or r.postal is null then 7
        else 8 end stage,
        r.kind='1' and r.role_match and p.clean local_match
       from missing m join peers p using(org)
       left join qualified r on r.npi=p.npi and r.county=m.county
       left join offices o on o.npi=p.npi)
       select county,provider_id,cents,list(distinct amount order by amount) all_amounts,
         max(stage) stage,
         list(distinct amount order by amount) filter(where local_match) local_options
       from candidates group by all""")
    q("""create temp table explained as select county,provider_id,code,role,cents,all_amounts,local_options,
        case when not regexp_full_match(org,'t[0-9]{9}') then 'no typed billing key'
        when stage is null then 'no active POS11 term on bill'
        when stage=1 then 'median absent from active POS11 bill amounts'
        when stage=2 then 'incomplete group or amount'
        when stage=3 then 'no registry county member at amount'
        when stage=4 then 'no local primary individual at amount'
        when stage=5 then 'no role match at display city'
        when stage=6 then 'no matching individual in BFT directory'
        when stage=7 then 'directory city or ZIP mismatch'
        else 'practice threshold or other unresolved evidence' end blocker
        from missing left join gap_features using(county,provider_id,cents)""")
    breakdown = q(
        """select blocker,count(*),count(distinct (county,provider_id)) from explained join catalog using(county) group by all order by 2 desc"""
    ).fetchall()
    require(
        sum(r[1] for r in breakdown) == 17132 and sum(r[2] for r in breakdown) == 2499,
        "Missing denominator drift",
    )
    return breakdown


def main():
    with (
        reservation(5_000_000) as root,
        ExitStack() as stack,
        duckdb.connect(config=CONFIG) as d,
    ):
        size = inputs(d, stack)
        result = {"codes": {}}
        folder = Path(
            tempfile.mkdtemp(
                prefix="bft-primary-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        for code in CODES:
            d.execute("begin transaction")
            result["codes"][code] = compare(d, code)
            print(code, result["codes"][code], flush=True)
            if code == "99213":
                result["missing_99213_reason_links_practices"] = gaps(d)
                saved = folder / "missing.parquet"
                d.execute(
                    "copy (from explained order by county,provider_id) to ? (format parquet,compression zstd)",
                    [str(saved)],
                )
                result["missing_sha"] = hashfile(saved)
                print(result["missing_99213_reason_links_practices"], flush=True)
            d.execute("rollback")
            (folder / "progress.json").write_text(json.dumps(result, indent=2))
        result["registry"] = REGISTRY
        result.update(
            private=True,
            credit=0,
            scope="Primary office, professional negotiated FFS outpatient POS11, same retained source and supported witness controls. Historical compatibility only. Production medians have no unique attribution. Missing retained witnesses are unresolved. Peer checks include every retained active office group for the anchor NPI or biller.",
            script=hashfile(Path(__file__)),
            source=SHA,
            network=NET,
            read_bytes=size,
            snapshot=SNAP,
            terms=TERMS,
            taxonomy=hold.PIN,
            candidate=bc.choices.PARENT,
        )
        path = folder / "report.json"
        path.write_text(json.dumps(result, indent=2))
        print(path, hashfile(path))


if __name__ == "__main__":
    main()
