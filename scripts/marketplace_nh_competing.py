"""Recheck NH 96751 direct links against both retained December HIX parts, read only."""

import json

import duckdb

from scripts.broad_roster import wa
from scripts.marketplace_multipart import PARTS
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

PINS = (
    "beca7afaba4987e1a3c10b08cc76d264a1552c894e445bc2f10eba5de0708b18",
    "87acde2b34118904e004b17610c30cf9119da69d2fae3c0d2287fa7ae6e035a0",
    "f40d2a1a3df0770dd676ed615cf40c8a8faf2cbafd3cfa814c02232c944f7ef0",
    "c463d76fe21d0e6e476d1afc893d690d9f418b3102eea2b27d83f7eb8f64d2a7",
    "e74fcf91ab4bd4f3b702e0d1755ac4f0a3e4410e6b933f87daa030e53cdebe72",
)


def load(db):
    reports = ROOT / "reports/national-discovery"
    src = reports / "multipart-u2nbfuw5"
    base = (
        ROOT
        / "staging/national-coverage/participation-zwptuwcg/NH/participation.parquet"
    )
    inst = reports / "outpatient-nr_rpkeh/NH.parquet"
    evidence = src / "evidence.json"
    folders = []
    for sha in PARTS:
        (folder,) = (ROOT / "normalized/national-coverage/billing").glob("*/" + sha)
        folders.append(folder)
    require(
        tuple(
            hashfile(p)
            for p in [base, inst, evidence, *[f / "audit.json" for f in folders]]
        )
        == PINS,
        "NH audit input drift",
    )
    meta = json.loads(evidence.read_bytes())
    require([r["digest"] for r in meta["routes"]] == PARTS, "NH source drift")
    for ix, (folder, sha) in enumerate(zip(folders, PARTS)):
        audit = json.loads((folder / "audit.json").read_bytes())
        require(
            audit["route"] == meta["routes"][ix]
            and not audit["unresolved"]
            and all(hashfile(folder / k) == v for k, v in audit["hashes"].items()),
            "NH normalized drift",
        )
        for k in ("practices.parquet", "supported.parquet"):
            require(
                hashfile(src / sha / k) == meta["hashes"][sha + "/" + k],
                "NH support drift",
            )
    for k, path in (("accepted", base), ("facility", inst)):
        db.read_parquet(path).create_view(k)
    for k in ("providers", "rates", "rate_providers", "practices", "supported"):
        paths = [src / s for s in PARTS] if k in ("practices", "supported") else folders
        db.read_parquet(
            [str(p / (k + ".parquet")) for p in paths], filename=True
        ).create_view(k + "_input")
        db.execute(
            f"create view {k} as select * exclude(filename),split_part(filename,'/',-2) part from {k}_input"
        )

    db.execute(
        """create temp table base as select row_number() over() id,* from accepted"""
    )
    db.execute("""create temp table links as
      select distinct b.id,s.npi,s.billing_npi,s.provider_group_id,null::bigint rate_id
      from supported s join practices p using(part,county,provider_id,org)
      join base b using(county,plan_id,network,code,role,basis,cents,modifier,snapshot,source_sha)
      where s.part=s.source_sha and p.provider=b.provider and p.city=b.city and b.billing_class='professional'
      and s.tier='PARTICIPATING' and s.last_updated_on=b.directory_date
      union
      select b.id,f.npi,f.npi,f.provider_group_id,f.rate_group_id
      from facility f join base b using(county,plan_id,network,code,basis,cents,source_sha,city,billing_class,snapshot)
      where b.billing_class='institutional' and f.tier='PARTICIPATING' and f.last_updated_on=b.directory_date and f.in_basket""")
    require(
        db.execute("select count(distinct id) from links").fetchone() == (2412,)
        and db.execute("select count(*) from base").fetchone() == (2412,),
        "NH support drift",
    )
    db.execute("create temp table allowed(code varchar,role varchar,places varchar[])")
    db.executemany(
        "insert into allowed values(?,?,?)",
        [
            (c, r, list(pos))
            for c, r in db.execute(
                "select distinct code,role from base where billing_class='professional'"
            ).fetchall()
            for s, m, pos in wa.rules("CPT" if c.isdigit() else "HCPCS", c)
            if not m and r in (s, s + "-care")
        ],
    )
    db.execute("""create temp table targets as select distinct b.*,l.* exclude(id),
      case when b.billing_class='institutional' then ['22'] else a.places end allowed_pos
      from base b join links l using(id) left join allowed a using(code,role)""")
    db.execute("""create temp table people as select distinct part,provider_group_id,npi,tin,tin_type,business_name
       from providers semi join targets using(npi)""")
    db.execute(
        """create temp table terms as select r.*,p.provider_group_id from rates r join rate_providers p using(part,rate_group_id)"""
    )


def compare(db):
    q = db.execute
    q("""create temp table matches as select t.*,p.part,p.provider_group_id alt_group,p.tin,p.tin_type,p.business_name,
        r.rate_group_id,r.billing_code_type,r.billing_class alt_class,r.negotiated_type alt_basis,r.negotiated_rate,
        r.modifiers,r.setting alt_setting,r.negotiation_arrangement,r.expiration_date expiry,r.service_codes pos,
        list_intersect(t.allowed_pos,string_split(r.service_codes,',')) places
      from targets t join people p using(npi) join terms r
      on p.part=r.part and p.provider_group_id=r.provider_group_id and t.code=r.billing_code""")
    q("""create temp table anchors as select * from matches
        where source_sha=part and provider_group_id=alt_group and (rate_id is null or rate_id=rate_group_id)
        and tin_type='npi' and tin=billing_npi and billing_class=alt_class and basis=alt_basis
        and billing_code_type in ('CPT','HCPCS','CPT/HCPCS') and modifiers=modifier and modifier=''
        and negotiation_arrangement='ffs' and alt_setting in ('both','outpatient') and setting='outpatient'
        and (billing_class='professional' or (alt_setting='outpatient' and pos='22'))
        and try_cast(expiry as date)>=date '2027-01-01' and len(places)>0
        and cents>0 and abs(negotiated_rate*100-cents)<0.000001""")
    require(
        q(
            """select count(*) from targets anti join anchors using(id,npi,billing_npi,provider_group_id)"""
        ).fetchone()
        == (0,),
        "Missing NH price anchor",
    )
    q("""create temp table reviewed as
      select m.*,a.rate_group_id anchor_rate,a.places anchor_pos,
      case
        when m.tin_type<>'npi' or m.tin<>m.billing_npi then 'different billing'
        when m.alt_class<>m.billing_class then 'different class'
        when m.modifiers<>m.modifier then 'different modifier'
        when m.alt_setting='inpatient' then 'different setting'
        when try_cast(m.expiry as date)<m.snapshot then 'expired before snapshot'
        when length(m.pos)>0 and not list_has_any(a.places,m.places) then 'different POS'
        when m.alt_setting in ('outpatient','both') and m.billing_code_type in ('CPT','HCPCS','CPT/HCPCS')
         and m.negotiation_arrangement='ffs' and m.alt_basis=m.basis and m.tin_type='npi' and m.tin=m.billing_npi
         and m.billing_class=m.alt_class and m.modifiers=m.modifier and try_cast(m.expiry as date)>=date '2027-01-01'
         and list_has_any(a.places,m.places) and abs(m.negotiated_rate*100-m.cents)<0.000001 then 'same amount'
        else 'hold' end decision
      from anchors a join matches m using(id,npi,billing_npi,provider_group_id)""")
    q("""create temp view rejected as select * from base semi join
       (select id from reviewed where decision='hold' union all
       select id from base qualify count(distinct cents) over(partition by plan_id,county,code,provider,city,billing_class,role,modifier)>1)
       using(id)""")
    return {
        key: q(sql).fetchall()
        for key, sql in {
            "provider_groups": "select part,count(distinct provider_group_id),count(distinct nullif(business_name,'')) from people group by all order by 1",
            "part_terms": "select part,billing_class,negotiated_type,setting,negotiation_arrangement,min(expiration_date),max(expiration_date),count(*),count_if(modifiers<>'') from terms group by all order by 1,2,3,4,5",
            "links_units": "select billing_class,basis,count(*),count(distinct(plan_id,county,code)) from base group by all order by 1,2",
            "screen": "select billing_class,decision,count(distinct id),count(distinct (part,alt_group,rate_group_id)),count(distinct id) filter(part<>source_sha) from reviewed group by all order by 1,2",
            "held": "select billing_class,basis,count(*),count(distinct(plan_id,county,code)) from rejected group by all order by 1,2",
            "collapsed": "select count(*) from (select plan_id,county,code,provider,city,billing_class,role,modifier from base group by all having count(distinct cents)>1)",
        }.items()
    }


def run():
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "450MB",
            "max_temp_directory_size": "0GB",
            "temp_directory": "",
        }
    ) as db:
        load(db)
        return compare(db)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
