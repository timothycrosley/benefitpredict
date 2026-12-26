"""Oscar OH020 role/setting and biller veto audit. Local metadata only, no admissions."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts import marketplace_oscar_residual as prior
from scripts.marketplace_bcbstx_overlap import role_pos
from scripts.marketplace_oscar_overlap import checked, load
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation
from tests.benchmark_marketplace_fl066_pos import check, peak_kib

OUT = ROOT / "reports/national-coordination/integration"
BASE = ROOT / "reports/national-discovery/oscar-oh-5iw1mumz"
AUDIT = BASE.parent / "oscar-residual-56ck1ww_"
PIN = "9a6585fce53b0f5ab60a8a1c546b493b3b8cd3ab550c9882d34065fa68b358dd"
OTHER, TYPED = prior.PINS["OH007"]
KEY = "plan_id,county,code"


def prepare(d):
    q = d.execute
    parent = json.loads(checked(prior.PARENT / "manifest.json", prior.PIN))
    load(
        d,
        "previous",
        prior.PARENT / "OH/participation.parquet",
        parent["states"]["OH"]["sha256"],
    )
    stats = prior.replay(d, "OH020", BASE)
    audit = json.loads(checked(AUDIT / "summary.json", PIN))["panels"]["OH020"]
    require(
        all(audit[k] == json.loads(json.dumps(v)) for k, v in stats.items()),
        "Original partitions changed",
    )
    load(d, "blocked", AUDIT / "OH020-rejected.parquet", audit["blocked_sha256"])
    require(
        not q(
            """(from rejected except all from blocked) union all (from blocked except all from rejected) limit 1"""
        ).fetchall(),
        "Blocked file discrepancy",
    )
    q(
        f"""create temp table lost as select distinct {KEY} from rejected anti join retained using({KEY})"""
    )
    require(q("select count(*) from lost").fetchone() == (1080,), "Loss count")
    q("""create temp table anchored as
         select r.*,b.provider,b.city display_city,b.org,
            r.expires expiration_date,r.as_of::date directory_date,
            regexp_replace(upper(b.provider),'[^A-Z0-9]','','g') alias_key
         from reviewed r join billing b using(county,provider_id)""")
    q(f"""create temp table source_links as select a.*,p.plan_id is not null disputed,l.code is not null lost,
        row_number() over(order by a.plan_id,a.county,a.code,a.npi,a.provider_group_id,a.rate_group_id) link_id
         from anchored a semi join panel using({prior.KEY})
         left join (select distinct {prior.KEY} from rejected) p using({prior.KEY})
         left join lost l using({KEY})""")
    require(
        not q(
            f"from panel anti join source_links using({prior.KEY}) limit 1"
        ).fetchall(),
        "Missing source",
    )
    q(
        """create temp table scoped(code varchar,role varchar,service_codes varchar,pos varchar[])"""
    )
    d.executemany(
        "insert into scoped values(?,?,?,?)",
        [
            (c, r, s, role_pos(c, r, s))
            for c, r, s in q(
                "select distinct code,role,service_codes from source_links"
            ).fetchall()
        ],
    )
    q("""create temp table explicit as select s.*,unnest(p.pos) pos
       from source_links s join scoped p using(code,role,service_codes)""")
    q("""create temp table wanted as select *,[pos] scope,row_number() over() idx from (
        select distinct npi,ein,code,service_codes,pos,cents,expires,provider_group_id,rate_group_id from explicit)""")
    sibling = json.loads(checked(BASE / "OH007-evidence.json", OTHER))
    folder = Path(sibling["source"])
    typed = json.loads(checked(folder / "evidence.json", TYPED))
    require(
        sibling["hold"] == []
        and sibling["products"] == ["45845OH010"]
        and sibling["products"] != prior.NETWORKS["OH020"][3]
        and folder.name == prior.NETWORKS["OH007"][4] == typed["inputs"]["digest"],
        "Sibling scope",
    )
    for kind in ("providers", "rates", "rate_providers"):
        q(f"create temp view OH020{kind} as from {kind}")
        f = kind + ".parquet"
        load(d, "OH007" + kind, folder / f, typed["hashes"][f])
    for t in (
        "typed",
        "offers",
        "needed",
        "reviewed",
        "anchored",
        "decisions",
        "screened",
        "evidence",
        "previous",
        "panel",
        "rejected",
        "retained",
        "blocked",
    ):
        q(f"drop table {t}")
    for tag in ("OH020", "OH007"):
        check(d, tag)
    return stats


def adjudicate(d):
    q = d.execute
    q("""create temp table outcome as with named as (
        select npi,provider_group_id,replace(tin,'-','') ein,
            min(regexp_replace(upper(business_name),'[^A-Z0-9]','','g')) business,
            count(distinct business_name) names
        from providers where tin_type='ein' group by all),
        amounts as (
        select u.*,a.same_pair,a.conflict,a.exact_term,a.multi_bill,
          ar.neutral_conflict,ar.bill_conflict,ar.alternative_conflict,ar.peer_conflict,
          coalesce(b.conflict or b.multi_bill,false) other_issuer_conflict,
          coalesce(br.pair_terms,false) other_issuer_match,
          coalesce(g.names=1 and g.business=u.alias_key and alias_key<>'',false) named,
          coalesce(org='t'||u.ein and u.ein<>'000000000' and cents>=20 and city=display_city
          and regexp_full_match(u.npi,'1[0-9]{9}') and alias_key<>'' and
          count(distinct (u.ein,u.cents)) over(partition by county,alias_key,display_city,code,role,pos)=1,false) identifiable
        from explicit u join wanted using(npi,ein,code,service_codes,pos,cents,expires,provider_group_id,rate_group_id)
          join OH020check a using(idx) join OH020reasons ar using(idx)
          left join OH007check b using(idx) left join OH007reasons br using(idx)
          left join named g using(npi,ein,provider_group_id))
       select *,exact_term and not conflict and not multi_bill and identifiable and named conditional
       from amounts""")
    require(
        q("select count(*)=(select count(*) from explicit) from outcome").fetchone()[0],
        "Unaccounted explicit witness",
    )
    q("""create temp table waterfall as with flags as (
       select plan_id,county,code,bool_or(exact_term) exact,bool_or(exact_term and not same_pair) stable,
        bool_or(exact_term and not bill_conflict) bill_ok,bool_or(exact_term and not conflict and not multi_bill) local_ok,
        bool_or(exact_term and not conflict and not multi_bill and identifiable) clear_display,
        bool_or(conditional) named,bool_or(conditional and other_issuer_match) both_files
       from outcome where lost group by all)
       select *,case when exact is null then '1 no explicit role POS' when not exact then '2 term not located'
         when not stable then '3 same clinician and biller conflict' when not bill_ok then '4 same biller peer conflict'
         when not local_ok then '5 alternate biller'
         when not clear_display then '7 billing identity' when not named then '8 name disagreement'
         when not both_files then '9 conditional single panel' else '10 conditional both panels' end reason
       from lost left join flags using(plan_id,county,code)""")
    return q(
        "select reason,count(*),count(distinct(plan_id,county)) from waterfall group by reason order by 1"
    ).fetchall()


def counts(d):
    q = d.execute
    result = {}
    for key, pred in {
        "explicit": "true",
        "same_pair": "same_pair",
        "any_conflict": "conflict",
        "alternate_biller": "multi_bill",
        "universal_conflict": "neutral_conflict",
        "other_peer": "peer_conflict",
        "alternate_conflict": "alternative_conflict",
        "other_issuer_control": "other_issuer_conflict",
        "pos_11": "pos='11'",
        "role_99213": "pos='11' and code='99213' and role='primary'",
        "conditional": "conditional",
        "both": "conditional and other_issuer_match",
    }.items():
        result[key] = (
            q(f"""select count(distinct link_id),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)),
             count(distinct npi),count(distinct ein) from outcome where lost and {pred}""").fetchone()
        )
    result["lost_source"] = (
        q("""select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)),
          count(distinct npi),count(distinct ein) from source_links where lost""").fetchone()
    )
    return result


def controls(d):
    q = d.execute
    # Compare normalized raw monetary terms before choosing any POS, group or role.
    # A CSTM-00 location cannot establish a specific place, so any explicit location
    # competes with that unscoped offer in this sensitivity test.
    q("""create temp table broad as with offers_all as (
         select p.npi,case when p.tin_type='ein' then replace(p.tin,'-','') end ein,
            rp.provider_group_id pg,r.rate_group_id rg,r.billing_code code,
            r.negotiated_rate*100 amount,r.service_codes places,r.setting,
            r.expiration_date::date expiry
         from providers p join rate_providers rp using(provider_group_id)
         join rates r using(rate_group_id)
         where r.billing_class='professional' and r.modifiers='' and r.negotiated_type='negotiated'
           and r.negotiation_arrangement='ffs' and r.setting in ('both','outpatient')
           and try_cast(expiration_date as date)>=date '2027-01-01'),
         subset as (select * from offers_all where npi in (select npi from source_links) or ein in (select ein from source_links)),
         pair as (select s.*,p.amount,p.pg,p.rg,p.places,p.setting other_setting,p.expiry,
           p.npi=s.npi person,p.ein=s.ein bill,abs(p.amount-s.cents)>=1e-6 differs,
           s.service_codes=p.places and s.setting=p.setting and s.expires=p.expiry same_terms
         from source_links s join subset p on s.code=p.code and p.npi=s.npi
         where s.service_codes='CSTM-00' or p.places='CSTM-00' or list_has_any(string_split(s.service_codes,','),string_split(p.places,',')) union all select s.*,p.amount,p.pg,p.rg,p.places,p.setting other_setting,p.expiry,
           p.npi=s.npi person,p.ein=s.ein bill,abs(p.amount-s.cents)>=1e-6 differs,
           s.service_codes=p.places and s.setting=p.setting and s.expires=p.expiry same_terms
         from source_links s join subset p on s.code=p.code and p.ein=s.ein and p.npi is distinct from s.npi
         where s.service_codes='CSTM-00' or p.places='CSTM-00' or list_has_any(string_split(s.service_codes,','),string_split(p.places,',')))
         select link_id,plan_id,county,code,lost,disputed,service_codes='CSTM-00' neutral,
           bool_or(person and bill and differs) directly_conflicting,
           bool_or(person and bill and differs and same_terms) identical_scope,
           bool_or(not person and bill and differs) other_npi,
           bool_or(person and not bill and differs) other_biller,
           min(amount) filter(person and bill) low_cents,max(amount) filter(person and bill) high_cents,
           count(distinct amount) filter(person and bill) amounts
         from pair group by all""")
    require(
        q("select count(*)=(select count(*) from source_links) from broad").fetchone()[
            0
        ],
        "Missing monetary term",
    )
    q("""create temp table control as select plan_id,county,code,lost,bool_and(neutral) all_neutral,
             bool_and(directly_conflicting) all_same_pair,bool_and(identical_scope) all_same_scope,
             bool_and(other_npi or other_biller) all_other_conflict,bool_or(other_npi) other_npi,bool_or(other_biller) other_biller,
             min(amounts) least_variants,max(amounts) most_variants
       from broad where lost or not disputed group by all""")
    require(
        q("select count(*),countif(not lost) from control").fetchall()
        == [(8440, 7360)],
        "Control mismatch",
    )
    q("""create temp table retained_scope as with explicit_key as (
        select plan_id,county,code,bool_or(conditional) named_clear,bool_or(not conflict) stable,
          bool_or(not conflict and not multi_bill) sole,bool_or(not conflict and not multi_bill and identifiable) clear_id,
          bool_or(conditional and role='primary' and pos='11' and code='99213') office
        from outcome where not disputed group by all)
        select c.plan_id,c.county,c.code,office,
          case when all_neutral then '1 unscoped POS'
            when stable is null then '2 no role-compatible POS'
            when not stable then '3 competing amount'
            when not sole then '4 alternate biller'
            when not clear_id then '5 billing display ambiguity'
            when not named_clear then '6 billing label mismatch'
            else '7 stable named biller' end reason
          from control c left join explicit_key using(plan_id,county,code) where not lost""")
    scope = q(
        "select reason,count(*),count(distinct(plan_id,county)),countif(office) from retained_scope group by 1 order by 1"
    ).fetchall()
    require(sum(r[1] for r in scope) == 7360, "Incomplete retention audit")
    return {
        "retained_waterfall": scope,
        "retained_fields": ["reason", "units", "pairs", "primary_99213"],
        "fields": [
            "lost",
            "only_neutral",
            "units",
            "any_same_pair_on_every_link",
            "same_pos_setting_expiry_different_amount_on_every_link",
            "other_npi_or_biller_conflict_on_every_link",
            "units_with_other_npi",
            "units_with_other_biller",
            "min_same_pair_amounts",
            "max_same_pair_amounts",
        ],
        "counts": q("""select lost,all_neutral,count(*),countif(all_same_pair),countif(all_same_scope),
                 countif(all_other_conflict),countif(other_npi),countif(other_biller),min(least_variants),max(most_variants)
               from control group by 1,2 order by 1,2""").fetchall(),
        "retained_explicit": q("""select conflict,other_issuer_conflict,named,count(distinct(plan_id,county,code)),count(distinct(plan_id,county))
          from outcome where not disputed group by all order by 1,2,3""").fetchall(),
        "retained_broad_conflicts": q(
            """select county,code,count(*) from control where not lost and all_other_conflict group by all order by 1,2"""
        ).fetchall(),
    }


def run():
    with (
        reservation(8_000_000),
        duckdb.connect(
            config={
                "threads": 1,
                "max_temp_directory_size": "0GB",
                "memory_limit": "225MB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        stats = prepare(d)
        waterfall = adjudicate(d)
        tally = counts(d)
        sensitivity = controls(d)
        require(sum(r[1] for r in waterfall) == 1080, "Nonexclusive reason assignment")
        output = Path(tempfile.mkdtemp(prefix="oh020-pos-", dir=data_directory(OUT)))
        files = {}
        for name, fields in [
            ("control", "*"),
            ("retained_scope", "*"),
            ("waterfall", "*"),
            ("outcome", "* exclude(ein,org)"),
        ]:
            f = output / (name + ".parquet")
            d.execute(
                f"copy (select {fields} from {name} order by county,plan_id,code) to ? (format parquet,compression zstd)",
                [str(f)],
            )
            files[f.name] = hashfile(f)
        summary = {
            "private": True,
            "credit": 0,
            "parent": prior.PIN,
            "source": prior.PINS["OH020"],
            "residual": PIN,
            "other_issuer": [OTHER, TYPED],
            "before": stats,
            "metrics": ["links", "units", "pairs", "npis", "billing_ids"],
            "overlaps": tally,
            "controls": sensitivity,
            "waterfall": waterfall,
            "files": files,
            "peak_kib": peak_kib(),
            "limits": [
                "OH007 (45845) belongs to a different issuer from OH020 (29341). It is a sensitivity control only and cannot veto or supply a contract.",
                "Waterfall and overlap tables use lost plan-county-code keys only. Controls separately include retained units. Neutral conflict is all-POS sensitivity only. Waterfall exclusive by key. Overlap metrics, providers and pairs are not additive.",
                "One explicit authorized POS with no competing term and an exact displayed name is a historical lead. No current service, billing site or plan entitlement inferred.",
            ],
        }
        path = output / "summary.json"
        path.write_text(json.dumps(summary, indent=2))
        print(
            path,
            hashfile(path),
            waterfall,
            sensitivity["counts"],
            sensitivity["retained_waterfall"],
            peak_kib(),
        )


def cluster_inputs(d):
    """Re-use the signed loss cohort. Keep all provider identifiers in memory only."""
    receipt = "aad4998b54593bfc6ed0482a00eef93364ee56acba27ed9eec6ec6c20a9a2a6d"
    folder = OUT / "oh020-pos-u64svfcd"
    previous = json.loads(checked(folder / "summary.json", receipt))
    load(
        d, "loss", folder / "waterfall.parquet", previous["files"]["waterfall.parquet"]
    )
    evidence, terms = prior.PINS["OH020"]
    m = json.loads(checked(BASE / "OH020-evidence.json", evidence))
    source = Path(m["source"])
    projection = json.loads(checked(source / "evidence.json", terms))
    require(
        m["products"] == ["29341OH010"]
        and m["hold"] == []
        and m["group"] == "accepted"
        and projection["inputs"]["network"] == prior.NETWORKS["OH020"][0]
        and m["sha256"] == source.name == projection["inputs"]["digest"],
        "Product scope",
    )
    for table in ("providers", "rates", "rate_providers"):
        f = table + ".parquet"
        load(d, table, source / f, projection["hashes"][f])
    load(
        d,
        "original",
        BASE / "OH020-supported.parquet",
        m["files"]["OH020-supported.parquet"],
    )
    load(d, "billing", Path(m["identity_path"]), m["identity"])
    q = d.execute
    q("""create temp table links as select s.plan_id,s.county,s.code,s.role,s.npi,substring(b.org,2) ein,
          s.setting,s.service_codes,s.expires,s.provider_group_id,s.rate_group_id,s.cents
        from original s join billing b using(county,provider_id) semi join loss using(plan_id,county,code)""")
    require(
        q("select count(*),count(distinct(plan_id,county,code)) from links").fetchall()
        == [(1320, 1080)],
        "Wrong target sample",
    )
    q(
        """create temp table observations as select distinct npi,ein,code,role,setting,service_codes,expires from links"""
    )
    q("""create temp table alts as select distinct o.*,p.provider_group_id gid,r.rate_group_id rid,
           round(negotiated_rate*100)::bigint amount,p.business_name,
           coalesce(r.billing_code_type in ('CPT','HCPCS') and isfinite(negotiated_rate) and negotiated_rate>0
           and abs(100*negotiated_rate-round(100*negotiated_rate))<1e-6,false) precise,
           r.billing_code_type coding
        from observations o join providers p on p.npi=o.npi and p.tin_type='ein' and replace(p.tin,'-','')=o.ein
        join rate_providers rp using(provider_group_id) join rates r using(rate_group_id)
        where r.billing_code=o.code and r.service_codes=o.service_codes and r.setting=o.setting
          and r.expiration_date::date=o.expires and r.billing_class='professional' and r.modifiers=''
          and r.negotiated_type='negotiated' and r.negotiation_arrangement='ffs'""")
    require(
        q("""select count(*) from links l anti join alts a on l.provider_group_id=a.gid and l.rate_group_id=a.rid
       and l.ein=a.ein and l.npi=a.npi and l.cents=a.amount and l.code=a.code and l.role=a.role""").fetchone()[
            0
        ]
        == 0,
        "Original missing",
    )
    require(
        not q("from alts where not precise limit 1").fetchall(), "Non-cent observation"
    )
    return {
        "pin": receipt,
        "product": m["products"],
        "header": projection["inputs"]["network"],
        "index": m["index"],
        "source": m["sha256"],
    }


def cluster_rates(d):
    """Distinguish amounts recurring within a membership set from those between rosters."""
    q = d.execute
    q("""create temp table rosters as with members as (
        select distinct provider_group_id gid,npi,tin_type,replace(tin,'-','') tin,
             regexp_replace(upper(business_name),'[^A-Z0-9]','','g') label
        from providers where provider_group_id in (select gid from alts)),
        signatures as (select gid,list(distinct (npi,tin_type,tin) order by (npi,tin_type,tin)) members,
             count(distinct (tin_type,tin)) bills,count(distinct label) names,
             count(distinct npi) people from members group by gid)
        select gid,dense_rank() over(order by members) roster,bills,names,people from signatures""")
    q("""create temp table clusters as with groups as (
        select a.*,r.* exclude(gid),
          min(amount) over (partition by npi,ein,code,role,service_codes,setting,expires,gid)
           <> max(amount) over (partition by npi,ein,code,role,service_codes,setting,expires,gid) multi_price_gid,
          min(amount) over (partition by npi,ein,code,role,service_codes,setting,expires,roster)
           <> max(amount) over (partition by npi,ein,code,role,service_codes,setting,expires,roster) multi_price_roster
        from alts a join rosters r using(gid)),
        sets as (select npi,ein,code,role,service_codes,setting,expires,
          count(distinct gid) groups_seen,count(distinct rid) rates_seen,count(distinct roster) memberships,
          count(distinct business_name) billing_labels,count(distinct coding) codings,
          bool_or(multi_price_gid) same_gid_conflict,bool_or(multi_price_roster) same_roster_conflict,
          min(people) smallest,max(people) largest,max(bills) max_bills,max(names) max_names,
          list(distinct amount order by amount) amounts
        from groups group by all)
        select *,amounts[-1]-amounts[1] width_cents,100.0*(amounts[-1]-amounts[1])/amounts[1] spread,
          service_codes='CSTM-00' neutral from sets""")
    require(
        q(
            "select count(*)=(select count(*) from observations) and min(len(amounts))>=2 and max(codings)=1 from clusters"
        ).fetchone()[0],
        "Distinct prices not reproduced",
    )
    q("""create temp table linked as select distinct plan_id,county,c.*
          from clusters c join links using(npi,ein,code,role,service_codes,setting,expires)""")
    q("""create temp table keys as select plan_id,county,code,bool_and(neutral) neutral,max(spread) widest,min(spread) tightest,
          count(distinct amounts) price_sets,bool_and(same_gid_conflict) all_gid,
          bool_and(same_roster_conflict) all_roster,bool_and(billing_labels=1) same_name
        from linked group by all""")
    require(q("select count(*) from keys").fetchone()[0] == 1080, "Lost units drift")


def aggregate(d, sql):
    c = d.execute(sql)
    fields = [k[0] for k in c.description]
    return [dict(zip(fields, row, strict=True)) for row in c.fetchall()]


def subgroup_scope(d):
    q = d.execute
    # Compare entire provider-reference sets, not just the group that linked a target.
    q("""create temp table reference_sets as select rate_group_id rid,
        list(distinct provider_group_id order by provider_group_id) refs
        from rate_providers where rate_group_id in (select rid from alts) group by all""")
    q("""create temp table schedules as
        select code,role,service_codes='CSTM-00' neutral,refs,
           count(distinct rid) records,list(distinct amount order by amount) amounts,
           round(100.0*(max(amount)-min(amount))/min(amount),2) spread
         from alts join reference_sets using(rid) group by all""")
    q("""create temp table by_ref as select code,role,neutral,len(refs) reference_count,records,len(amounts) prices,spread,
         list_transform(amounts,lambda x:round(x/amounts[1],2)) ratios from schedules""")
    require(
        not q(
            "select code from by_ref group by code,role,neutral having max(prices)<2 limit 1"
        ).fetchall(),
        "Resolved by complete reference set",
    )
    return {
        "multi_amount_blocks": aggregate(
            d,
            """select code,role,prices,count(*) blocks from (
          select code,role,rid,count(distinct amount) prices from alts group by all having count(distinct amount)>1)
          group by all order by code,role""",
        ),
        "distribution": aggregate(
            d,
            """select neutral,groups_seen,rates_seen,len(amounts) prices,count(*) observations
         from clusters group by all order by all""",
        ),
        "by_references": aggregate(
            d, "select * from by_ref order by role,code,reference_count"
        ),
        "overlapping": aggregate(
            d,
            """select a.role,a.code,len(a.refs) first_size,len(b.refs) second_size,
         len(list_intersect(a.refs,b.refs)) common_references,len(list_intersect(a.amounts,b.amounts)) shared_prices,
         a.spread first_pct,b.spread second_pct
         from schedules a join schedules b using(code,role,neutral)
         where a.refs<b.refs order by a.role,a.code""",
        ),
        "ratios": aggregate(
            d,
            """select neutral,list_transform(amounts,lambda x:round(x/amounts[1],2)) ratios,
          count(*) keys,count(distinct code) codes from keys k join
          (select distinct plan_id,county,code,amounts from linked) v using(plan_id,county,code)
          group by all order by keys desc,ratios""",
        ),
        "unique_code_records": aggregate(
            d,
            """select count(distinct code) codes,count(distinct rid) rate_groups,
         count(distinct (rid,amount)) rate_amounts,count(distinct (code,amount)) code_amounts from alts""",
        ),
    }


def alternatives():
    with (
        reservation(2_000_000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "185MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        report = cluster_inputs(d)
        cluster_rates(d)
        report["subgroup"] = subgroup_scope(d)
        stats = """count(*) observations,count(distinct(npi,ein)) pairs,count(distinct amounts) price_sets,
          sum(len(amounts)) distinct_amount_observations,countif(same_gid_conflict) same_gid,
          countif(same_roster_conflict) same_roster,countif(memberships>1) differing_members,
          countif(billing_labels>1) mixed_billing_names,countif(max_bills>1) mixed_billers,
          countif(max_names>1) mixed_group_names,min(smallest) min_group,max(largest) max_group,
          countif(spread<=10) within_10,countif(spread<=25) within_25,countif(spread>100) over_double,
          round(min(spread),2) minimum_pct,round(median(spread),2) median_pct,
          round(max(spread),2) maximum_pct,median(width_cents) median_width_cents"""
        report["results"] = aggregate(
            d, f"select neutral,{stats} from clusters group by all order by 1"
        )
        report["by_role_code"] = aggregate(
            d,
            f"""select * from (
          select neutral,role,code,{stats} from clusters group by all)
          join (select neutral,role,code,count(distinct(plan_id,county)) plan_counties from linked group by all)
          using(neutral,role,code) order by neutral,role,code""",
        )
        report["keys"] = aggregate(
            d,
            """select neutral,count(*) units,countif(price_sets=1) one_set,countif(all_gid) same_gid,
          countif(all_roster) same_roster,countif(same_name) single_label,
          countif(widest<=10) all_within_10,countif(widest<=25) all_within_25,countif(tightest>100) all_over_double,
          round(median(widest),2) median_widest_pct from keys group by all order by 1""",
        )
        report["repeat_sets"] = aggregate(
            d,
            """select role,code,neutral,amounts cents,count(distinct (npi,ein)) pairs,
          count(distinct ein) bills from clusters group by all having count(distinct (npi,ein))>=2 order by pairs desc,role,code,cents""",
        )
        report.update(
            private=True,
            credit=0,
            peak_kib=peak_kib(),
            limits=[
                "A cluster fixes clinician, EIN, code, role, exact POS list, setting and expiration, restricted to FFS negotiated unmodified professional offers. Product assignments, contract identity and additional conditions are unresolved.",
                "Spread percent is 100 times (max minus min) divided by min. Thresholds are descriptive only, never claim estimates. Key statistics use one vote per lost listing and service, across provider observations.",
                "Group comparisons use the exact set of referenced group IDs per rate record. Ratios are rounded to two decimal places for pattern detection only. One displayed ratio may hide distinct cent values.",
                "No sub-contract market field in these retained projections. Repeated sets require at least two distinct clinician/biller pairs. No organization IDs, names, locations or individual identifiers exported.",
            ],
        )
        folder = Path(
            tempfile.mkdtemp(prefix="oh020-clusters-", dir=data_directory(OUT))
        )
        path = folder / "summary.json"
        path.write_text(json.dumps(report, indent=2, sort_keys=True))
        print(
            path,
            hashfile(path),
            report["subgroup"]["multi_amount_blocks"],
            report["subgroup"]["ratios"],
            report["subgroup"]["unique_code_records"],
            report["keys"],
            len(report["repeat_sets"]),
            peak_kib(),
        )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--alternatives", action="store_true")
    if parser.parse_args().alternatives:
        alternatives()
    else:
        run()
