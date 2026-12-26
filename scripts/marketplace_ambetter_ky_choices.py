"""Private Kentucky lower bound for comparable historical professional rates.
Only counts a distinct disclosed billing EIN once, independent of the number
of NPIs. Does not establish ownership or change service or participation counts.
"""

from collections import Counter
from pathlib import Path

from scripts import marketplace_ambetter_ranges_tx as audit
from scripts.national_release import hashfile
from scripts.national_verify import require

NETWORK = "72001:KYN001:2027"
PIN = "9d0059593910bbe6e7ac304e81b901d7ccca898e48fd5e56be86cf95aba4aaee"


def count_units(db):
    """One network and digest per connection. Never pool unlike service scopes."""
    q = db.execute
    q("""create temp table floor_units as with consistent as (
  select plan_id,county,code,setting,role,pos,bill from matches group by all having count(distinct cents)=1
  ), floor_scope as (
  select plan_id,county,code,setting,role,pos,count(*) billers from consistent group by all)
  select plan_id,county,code,max(billers) billers from floor_scope group by all""")

    return q(
        "select plan_id,county,code,billers from floor_units order by all"
    ).fetchall()


def replay(path):
    require(hashfile(path) == PIN, "KY participation drift")
    with audit.audit(ky=True) as db:
        db.read_parquet(str(path)).create_view("screened")
        q = db.execute
        q(
            """create temp table matches as
   select distinct s.plan_id,s.county,s.provider,s.city,s.role,s.code,s.cents,s.service_codes,s.setting,o.npi,o.bill,unnest(list_intersect(o.needed,string_split(r.places,','))) pos
   from screened s join ident i using(provider,city,county)
   join prior p on p.provider_id=i.provider_id and p.county=s.county and p.plan_id=s.plan_id and p.code=s.code and p.role=s.role and p.cents=s.cents and p.service_codes=s.service_codes and p.source_sha=s.source_sha and p.as_of=s.directory_date and p.expires=s.expiration_date and p.setting=s.setting
   join audited o on o.npi=p.npi and o.provider_id=p.provider_id and o.county=p.county and o.code=p.code and o.role=p.role and o.cents=p.cents and o.gid=p.provider_group_id and o.rid=p.rate_group_id and o.setting=p.setting and i.org='t'||o.bill
   join raw_rates r on r.gid=o.gid and r.code=o.code and r.cents=o.cents and r.setting=o.setting and r.places=p.service_codes
   where o.same_bill_amounts=1 and o.original>0 and o.origin='prior' and regexp_full_match(o.bill,'[0-9]{9}') and o.bill<>'000000000' and regexp_full_match(o.npi,'1[0-9]{9}')
   and r.kind='negotiated' and r.arrangement='ffs' and r.expires='12/31/9999' and r.exact and not r.conditions
   and s.network='72001:KYN001:2027' and s.year=2027 and s.billing_class='professional' and s.setting='outpatient' and s.disclosure_level='product' and s.modifier='' and s.basis='negotiated' and s.cents>0 and s.source_sha=? and s.snapshot=date '2026-12-02' and s.directory_date=date '2026-12-11'""",
            [audit.KY_SHA],
        )

        require(
            q("""select count(*) from screened anti join matches
      using(plan_id,county,provider,city,role,code,cents,service_codes,setting)""").fetchone()[
                0
            ]
            == 0,
            "Missing KY billing proof",
        )
        rows = count_units(db)
        parent = q(
            "select plan_id,county,code,count(*) links from screened group by all order by all"
        ).fetchall()
        require(
            len(rows) == len(parent) == 6512 and sum(x[3] for x in parent) == 20504,
            "KY unit count",
        )
        return parent, rows


def credit(db, parent, rows):
    """Check the entire admitted slice before updating just the lower bounds."""
    actual = db.execute(
        """select p.plan,p.county,p.code,p.price_links from product_unit p
   join rate_overlap_hold h on p.state=h.state and p.plan=h.plan_id and p.county=h.county and p.network=h.network
   where p.state='KY' and p.network=? and p.sha=? and p.basis='negotiated'
   order by 1,2,3""",
        (NETWORK, audit.KY_SHA),
    ).fetchall()
    require(
        actual == parent and len(parent) == len(rows) == len({r[:3] for r in rows}),
        "KY product evidence changed",
    )
    floors = Counter()
    for (plan, county, code, billers), p in zip(rows, parent, strict=True):
        require(
            (plan, county, code) == p[:3] and 0 < billers <= p[3], "KY biller support"
        )
        if billers >= 3:
            floors[plan, county] += 1
    units = Counter(r[:2] for r in rows)
    seen = set()
    for plan, county, n, old, qold in db.execute(
        """select c.plan,c.county,c.current_services,c.three_negotiated_floor,q.choices
 from current_basket c join listing_quality q using(state,county,plan)
 where c.state='KY' and c.network=?""",
        (NETWORK,),
    ):
        key = plan, county
        require(
            old == qold
            and old in (0, floors[key])
            and floors[key] <= units[key] <= n
            and key not in seen,
            "KY floor drift",
        )
        seen.add(key)
    require(units.keys() <= seen, "KY listing missing")
    updates = [(v, p, c) for (p, c), v in floors.items()]
    with db:
        for table, col in [
            ("current_basket", "three_negotiated_floor"),
            ("listing_quality", "choices"),
        ]:
            result = db.executemany(
                f"update {table} set {col}=? where state='KY' and plan=? and county=?",
                updates,
            )
            require(result.rowcount == len(updates), "KY duplicate or missing listing")
    return {
        "units": sum(floors.values()),
        "listings": len(floors),
        "ownership_verified": False,
    }


def apply(db):
    """Call after listing_quality.refresh, only on overlap-screened inventories."""
    if not db.execute(
        "select 1 from sqlite_master where type='table' and name='rate_overlap_hold'"
    ).fetchone():
        return {}
    (source,) = db.execute(
        "select version from imported where name='participation'"
    ).fetchone()
    return credit(db, *replay(Path(source) / "KY/participation.parquet"))
