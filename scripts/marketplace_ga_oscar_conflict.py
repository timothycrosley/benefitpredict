"""Offline Georgia Oscar office competition. No admission or patient-cost credit.

Verify conflict witnesses using the retained issuer office terms, not compact
price medians. Candidate rows require the original plan-specific directory and
historical compact match. Keep every network and billing entity separate.
"""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_roster import ROLES, wa
from scripts.marketplace_bcbstx_rates import codes
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PANELS = {
    "063": (
        "oscar-GA063-terms-oklyhfdj",
        "3f0a66f22fbf0cdc8c01cb65837162567649a4937a6ad96c2eef3b9a598ccda9",
        "0da3c1cededd66ea1ebff057102bef05f14847d3183b660b21154d96716d4df2",
    ),
    "065": (
        "oscar-GA065-terms-ok_u7f55",
        "a14631ef7e5459ec87054f670fde8757803f612736d9613585eb23e60c0239c5",
        "93a8e97b3675d4f00ad9a076dd2941ecb5b8ec668f87cf3993edbd854251dbdd",
    ),
}


def checked(p, pin):
    require(hashfile(p) == pin, "Drift " + str(p))
    return p


def load(d, key):
    folder, proof, projection = PANELS[key]
    path = ROOT / "reports/national-discovery" / folder
    meta = json.loads(checked(path / "evidence.json", proof).read_bytes())
    base = Path(meta["projection"])
    e = json.loads(checked(base / "evidence.json", projection).read_bytes())
    source = Path(e["source"])
    require(
        e["sha256"] == source.name and e["hold"] == ["58081GA001"],
        "Wrong Oscar product",
    )
    for p, files in [
        (source, meta["inputs"]),
        (path, meta["exports"]),
        (base, e["exports"]),
    ]:
        for name, pin in files.items():
            d.read_parquet(checked(p / name, pin)).create_view(
                Path(name).stem, replace=True
            )
    if key == "063":
        stage = Path(e["stage"])
        for name in ["plans.parquet", "prices.parquet"]:
            d.read_parquet(checked(stage / name, e["candidate"][name])).create_view(
                Path(name).stem
            )
        d.read_parquet(
            checked(
                ROOT / "compact/national-coverage/identity-32k4lt4n/GA-base.parquet",
                e["identity"],
            )
        ).create_view("ident")
        d.execute(
            """create temp table legacy as select p.* from prices p where network in
         (select network from plans where year=2027 and starts_with(plan_id,'58081GA001') and network is not null)
         and code in (from unnest(?))""",
            [codes()],
        )
    return e


def screen(d):
    q = d.execute
    q("""create or replace temp table offices as
      select distinct npi,replace(tin,'-','') ein,provider_group_id,billing_code code,rate_group_id,
        negotiated_rate*100 amount,service_codes,expiration_date::date expires,setting
      from providers join rate_providers using(provider_group_id) join rates using(rate_group_id)
      where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')
        and billing_class='professional' and negotiation_arrangement='ffs'
        and negotiated_type='negotiated' and setting in ('both','outpatient')
        and modifiers='' and billing_code_type in ('HCPCS','CPT')
        and expiration_date::date>=date '2027-01-01'
        and (service_codes='CSTM-00' or list_contains(string_split(service_codes,','),'11'))""")
    # A differing EIN alone isn't a same-biller contradiction. Keep it as a separate risk.
    q("""create or replace temp table conflicts as
      select npi,ein,code,count(distinct amount) variants,min(amount) low_amount,max(amount) high_amount,
      min(provider_group_id) filter(amount is not null) example_group
      from offices where service_codes<>'CSTM-00' group by all having count(distinct amount)>1""")
    q("""create or replace temp table offers as select npi,code,count(distinct ein) bills,
        count(distinct amount) amounts,min(amount) minimum_price,max(amount) maximum_price
        from offices group by all""")


def evaluate(d, e):
    q = d.execute
    rules = [
        (code, role, s)
        for code in codes()
        for role, m, pos in wa.rules("CPT" if code.isdigit() else "HCPCS", code)
        if not m and "11" in pos
        for s in ROLES[role]
    ]
    q(
        "create or replace temp table rules as select unnest(?) code,unnest(?) role,unnest(?) prefix",
        list(zip(*rules)),
    )
    q(
        """create or replace temp table active as select plan_id,county,network from plans
      where year=2027 and starts_with(plan_id,'58081GA001') and network=? and evidence='network-name match'""",
        [e["network"]],
    )
    q(
        """create or replace temp table historic as
       select network,county,provider_id,code,role,cents[1] cents,city,provider,substring(org,2) ein
       from legacy join ident using(county,provider_id)
       where network=? and sources=[?] and scope='provider scope unverified' and basis='negotiated'
       and modifier='' and len(cents)=1 and cents[1]>0 and snapshot=date '2026-12-01'
       and regexp_full_match(org,'t[0-9]{9}')""",
        [e["network"], e["sha256"]],
    )
    # Reconcile a specific raw rate row to the same group, NPI, EIN, code
    # and compact amount. An alternative on another EIN never rescues it.
    q("""create or replace temp table witnesses as with sites as (
      select distinct npi,county,city,postal,plan_ids,as_of,tax,street,suite
      from aligned where kind='1' and state='GA' and registry_match='aligned'
      and locality=city and postal=zip5 and trim(street)<>''
      and as_of::date between date '2025-12-25' and date '2026-12-25'),
      scope as (
      select distinct *,unnest(string_split(plan_ids,',')) plan_id from sites),
      matched as (
      select h.*,s.plan_id,s.npi,s.postal,s.street,s.suite,s.as_of,s.tax,
        p.provider_group_id,p.rate_group_id,p.business_name,p.expires,p.service_codes,p.consistent
      from proof p join scope s using(npi)
      join historic h using(county,city,ein,role,code,cents)
      semi join active using(county,plan_id,network)
      where exists (select 1 from offices o where o.npi=p.npi and o.ein=p.ein and o.code=p.code
      and o.provider_group_id=p.provider_group_id and o.rate_group_id=p.rate_group_id
      and o.setting='both' and o.expires=p.expires and o.service_codes=p.service_codes
      and o.service_codes<>'CSTM-00' and abs(o.amount-p.cents)<0.000001))
     select distinct m.*,c.variants>1 same_ein_conflict,bills,amounts,minimum_price,maximum_price
     from matched m join offers using(npi,code) left join conflicts c using(npi,ein,code)
     semi join (select distinct tax,code,role from (select distinct tax,unnest(string_split(tax,' ')) specialty from sites)
      join rules on starts_with(specialty,prefix)) using(tax,code,role)""")
    q("""create or replace temp table kept as select * from witnesses
       where consistent and bills=1 and amounts=1 and coalesce(same_ein_conflict,false)=false
       and abs(minimum_price-cents)<0.000001 and abs(maximum_price-cents)<0.000001
       and code in ('99202','99203','99204','99205','99211','99212','99213','99214','99215')
       and role='primary' and regexp_matches(tax,'(^| )(207Q|207R|208D)')
       and upper(trim(provider))=upper(trim(business_name))
       qualify count(distinct (street,suite)) over(partition by npi,county,plan_id,code)=1""")
    metrics = {}
    for name, sql in [
        (
            "baseline",
            "select plan_id,county,code from legacy join active using(network,county)",
        ),
        ("identity_match", "select * from witnesses"),
        ("competing_same_ein", "select * from witnesses where same_ein_conflict"),
        (
            "competing_multiple_eins",
            "select * from witnesses where bills>1 and amounts>1",
        ),
        ("held_primary", "select * from kept"),
    ]:
        metrics[name] = q(
            f"select count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),count(distinct county) from ({sql})"
        ).fetchone()
    metrics["zip_31324_unaligned_conflict_npis_keys"] = (
        q("""select count(distinct npi),count(*) from conflicts semi join
     (select npi from missing where zip5='31324' union select npi from other_site where zip5='31324') using(npi)""").fetchone()
    )
    q("select 1").fetchall()
    return metrics


def run():
    review = {
        "scope": "Historical GA Oscar network-name matches only. Unverified provider scope, no service delivery or 2027 direct proof. Do not restore from this review.",
        "credit": 0,
        "measure": ["listings", "services", "counties"],
        "panels": {},
    }
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "850MB",
            "temp_directory": "",
            "preserve_insertion_order": False,
        }
    ) as d:
        for key, receipts in PANELS.items():
            e = load(d, key)
            screen(d)
            metrics = evaluate(d, e)
            require(metrics["competing_same_ein"][1] > 0, "Expected a conflict")
            print(key, metrics, flush=True)
            review["panels"][key] = {
                "network": e["network"],
                "source_sha": e["sha256"],
                "url": e["url"],
                "receipts": receipts,
                "counts": metrics,
            }
            d.execute(f"""create temp table conflicts_{key} as select distinct w.network,w.plan_id,w.county,w.provider_id,w.npi,w.ein,
              w.code,w.role,w.cents,w.provider_group_id,w.rate_group_id,o.provider_group_id other_group,o.rate_group_id other_rate,
              o.amount other_cents,w.service_codes,o.service_codes other_places,o.expires
              from witnesses w join offices o using(npi,ein,code)
              where w.same_ein_conflict and abs(o.amount-w.cents)>0.000001 and o.service_codes<>'CSTM-00'""")
            d.execute(f"create temp table held_{key} as select *,0 credit from kept")
        with reservation(15_000_000) as root:
            out = Path(
                tempfile.mkdtemp(
                    prefix="ga-oscar-conflict-",
                    dir=data_directory(root / "reports/national-discovery"),
                )
            )
            for key, panel in review["panels"].items():
                for name in ("conflicts", "held"):
                    f = out / (name + "_" + key + ".parquet")
                    d.execute(
                        f"copy (from {name}_{key} order by all) to ? (compression zstd)",
                        [str(f)],
                    )
                    panel[f.name] = hashfile(f)
            dst = out / "manifest.json"
            dst.write_text(json.dumps(review, indent=2))
            print(dst, hashfile(dst))


if __name__ == "__main__":
    run()
