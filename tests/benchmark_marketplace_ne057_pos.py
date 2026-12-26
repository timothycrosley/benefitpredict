"""Oscar NE057 role/setting and biller veto audit. Local metadata only, no admissions."""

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
BASE = ROOT / "reports/national-discovery/oscar-ne-8_wk4rvq"
AUDIT = BASE.parent / "oscar-residual-56ck1ww_"
PIN = "9a6585fce53b0f5ab60a8a1c546b493b3b8cd3ab550c9882d34065fa68b358dd"
HOLD = "f00bf43b95d21f90a5d9e8dc00844f0de3496cb02fb5283c5d263d2ba066c3fc"
TYPED = "f845b427e7357be76fad2bc06728efefa9e12c5c5904b5eb63af47eaf68a7a14"
KEY = "plan_id,county,code"


def prepare(d):
    q = d.execute
    parent = json.loads(checked(prior.PARENT / "manifest.json", prior.PIN))
    load(
        d,
        "previous",
        prior.PARENT / "NE/participation.parquet",
        parent["states"]["NE"]["sha256"],
    )
    stats = prior.replay(d, "NE057", BASE)
    audit = json.loads(checked(AUDIT / "summary.json", PIN))["panels"]["NE057"]
    require(
        all(audit[k] == json.loads(json.dumps(v)) for k, v in stats.items()),
        "Original partitions changed",
    )
    load(d, "blocked", AUDIT / "NE057-rejected.parquet", audit["blocked_sha256"])
    require(
        not q(
            """(from rejected except all from blocked) union all (from blocked except all from rejected) limit 1"""
        ).fetchall(),
        "Blocked file discrepancy",
    )
    q(
        f"""create temp table lost as select distinct {KEY} from rejected anti join retained using({KEY})"""
    )
    require(q("select count(*) from lost").fetchone() == (1524,), "Loss count")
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
    sibling = json.loads(checked(BASE / "hold/NE073-evidence.json", HOLD))
    folder = Path(sibling["source"])
    typed = json.loads(checked(folder / "evidence.json", TYPED))
    require(
        sibling["hold"] == ["57424NE001"]
        and folder.name == prior.NETWORKS["NE073"][4] == typed["inputs"]["digest"],
        "Sibling scope",
    )
    for kind in ("providers", "rates", "rate_providers"):
        q(f"create temp view NE057{kind} as from {kind}")
        f = kind + ".parquet"
        load(d, "NE073" + kind, folder / f, typed["hashes"][f])
    for tag in ("NE057", "NE073"):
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
          coalesce(b.conflict or b.multi_bill,false) sibling_veto,
          coalesce(br.pair_terms,false) sibling_match,
          coalesce(g.names=1 and g.business=u.alias_key and alias_key<>'',false) named,
          coalesce(org='t'||u.ein and u.ein<>'000000000' and cents>=20 and city=display_city
          and regexp_full_match(u.npi,'1[0-9]{9}') and alias_key<>'' and
          count(distinct (u.ein,u.cents)) over(partition by county,alias_key,display_city,code,role,pos)=1,false) identifiable
        from explicit u join wanted using(npi,ein,code,service_codes,pos,cents,expires,provider_group_id,rate_group_id)
          join NE057check a using(idx) join NE057reasons ar using(idx)
          left join NE073check b using(idx) left join NE073reasons br using(idx)
          left join named g using(npi,ein,provider_group_id))
       select *,exact_term and not conflict and not multi_bill and not sibling_veto and identifiable and named conditional
       from amounts""")
    require(
        q("select count(*)=(select count(*) from explicit) from outcome").fetchone()[0],
        "Unaccounted explicit witness",
    )
    q("""create temp table waterfall as with flags as (
       select plan_id,county,code,bool_or(exact_term) exact,bool_or(exact_term and not same_pair) stable,
        bool_or(exact_term and not bill_conflict) bill_ok,bool_or(exact_term and not conflict and not multi_bill) local_ok,
        bool_or(exact_term and not conflict and not multi_bill and not sibling_veto) peer_ok,
        bool_or(exact_term and not conflict and not multi_bill and not sibling_veto and identifiable) clear_display,
        bool_or(conditional) named,bool_or(conditional and sibling_match) both_files
       from outcome where lost group by all)
       select *,case when exact is null then '1 no explicit role POS' when not exact then '2 term not located'
         when not stable then '3 same clinician and biller conflict' when not bill_ok then '4 same biller peer conflict'
         when not local_ok then '5 alternate biller' when not peer_ok then '6 sibling veto'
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
        "sibling_hold": "sibling_veto",
        "pos_11": "pos='11'",
        "role_99213": "pos='11' and code='99213' and role='primary'",
        "conditional": "conditional",
        "both": "conditional and sibling_match",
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
         pair as (select s.*,p.amount,p.pg,p.rg,p.places,p.setting other_setting,p.expiry,
           p.npi=s.npi person,p.ein=s.ein bill,abs(p.amount-s.cents)>=1e-6 differs,
           s.service_codes=p.places and s.setting=p.setting and s.expires=p.expiry same_terms
         from source_links s join offers_all p on s.code=p.code and (p.npi=s.npi or p.ein=s.ein)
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
        q("select count(*),countif(not lost) from control").fetchall() == [(2112, 588)],
        "Control mismatch",
    )
    return {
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
        "retained_explicit": q("""select conflict,sibling_veto,named,count(distinct(plan_id,county,code)),count(distinct(plan_id,county))
          from outcome where not disputed group by all order by 1,2,3""").fetchall(),
        "retained_broad_conflicts": q(
            """select county,code,count(*) from control where not lost and all_other_conflict group by all order by 1,2"""
        ).fetchall(),
    }


def run():
    with (
        reservation(2_000_000),
        duckdb.connect(
            config={
                "threads": 1,
                "max_temp_directory_size": "0GB",
                "memory_limit": "170MB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        stats = prepare(d)
        waterfall = adjudicate(d)
        tally = counts(d)
        sensitivity = controls(d)
        require(sum(r[1] for r in waterfall) == 1524, "Nonexclusive reason assignment")
        output = Path(tempfile.mkdtemp(prefix="ne057-pos-", dir=data_directory(OUT)))
        files = {}
        for name, fields in [
            ("control", "*"),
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
            "source": prior.PINS["NE057"],
            "residual": PIN,
            "sibling": [HOLD, TYPED],
            "before": stats,
            "metrics": ["links", "units", "pairs", "npis", "billing_ids"],
            "overlaps": tally,
            "controls": sensitivity,
            "waterfall": waterfall,
            "files": files,
            "peak_kib": peak_kib(),
            "limits": [
                "Waterfall and overlap tables use lost plan-county-code keys only. Controls separately include retained units. Neutral conflict is all-POS sensitivity only. Waterfall exclusive by key. Overlap metrics, providers and pairs are not additive.",
                "One explicit authorized POS with no competing term and an exact displayed name is a historical lead. No current service, billing site or plan entitlement inferred.",
            ],
        }
        path = output / "summary.json"
        path.write_text(json.dumps(summary, indent=2))
        print(path, hashfile(path), waterfall, sensitivity, peak_kib())


if __name__ == "__main__":
    run()
