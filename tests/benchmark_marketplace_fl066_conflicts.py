"""Strict historical Oscar FL066 conflict veto. Offline, no coverage changes."""

import hashlib
import json
from pathlib import Path

import duckdb

from scripts.marketplace_bcbstx_overlap import role_pos
from scripts.marketplace_oscar_residual import PINS
from scripts.marketplace_oscar_tx_expand import NETWORKS
from scripts.national_verify import require
from scripts.wa_storage import ROOT, reservation

BASE = ROOT / "reports/national-discovery/oscar-fl-15n2_3jo"
HOLD = "e1351cf0dbc93a93663927fb92ac9dbd3cec16a24ca041e2258f605650147225"


def inputs(d):
    size = 0

    def read(path, pin):
        nonlocal size
        size += path.stat().st_size
        require(
            size <= 30_000_000 and not path.is_symlink(),
            "Unexpected input size or link",
        )
        raw = path.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == pin, "Input drift " + path.name)
        return raw

    def load(name, path, pin):
        nonlocal size
        read(path, pin)
        size += path.stat().st_size
        require(size <= 30_000_000, "Replay cap")
        d.execute(f"create temp table {name} as from read_parquet(?)", [str(path)])

    for tag in ("FL066", "FL070"):
        p1, p2 = PINS[tag]
        accepted = json.loads(read(BASE / (tag + "-evidence.json"), p1))
        source = Path(accepted["source"])
        meta = json.loads(read(source / "evidence.json", p2))
        require(
            accepted["sha256"]
            == source.name
            == NETWORKS[tag][4]
            == meta["inputs"]["digest"],
            "Panel drift",
        )
        for table in ("providers", "rates", "rate_providers"):
            name = table + ".parquet"
            load(tag + table, source / name, meta["hashes"][name])
        if tag == "FL066":
            folder = BASE / "hold"
            held = json.loads(read(folder / "FL066-evidence.json", HOLD))
            require(
                held["group"] == "review"
                and held["hold"] == ["21525FL001"]
                and all(
                    held[k] == accepted[k]
                    for k in (
                        "network",
                        "sha256",
                        "source",
                        "directory",
                        "identity",
                        "products",
                        "index",
                    )
                ),
                "Wrong hold",
            )
            for table in ("supported", "listed", "catalog"):
                name = "FL066-" + table + ".parquet"
                load(table, folder / name, held["files"][name])
            load(
                "billing",
                ROOT / "compact/national-coverage/identity-32k4lt4n/FL-base.parquet",
                held["identity"],
            )
    return size


def targets(d):
    q = d.execute
    require(
        not q(
            """from supported s anti join listed using(plan_id,npi,postal,city,county,as_of,shard) limit 1"""
        ).fetchall(),
        "Missing directory witness",
    )
    require(
        not q(
            """from supported anti join (from catalog where held and starts_with(plan_id,'21525FL001') and network=?) using(plan_id,county) limit 1""",
            [NETWORKS["FL066"][2]],
        ).fetchall(),
        "Wrong product or panel",
    )
    q(
        "create temp table places(code varchar, role varchar, service_codes varchar, scope varchar[])"
    )
    d.executemany(
        "insert into places values(?,?,?,?)",
        [
            (c, r, p, role_pos(c, r, p))
            for c, r, p in q(
                "select distinct code,role,service_codes from supported"
            ).fetchall()
        ],
    )
    q("""create temp table leads as
       select s.*,b.provider,substring(b.org,2) ein,p.scope,
           coalesce(regexp_full_match(b.org,'t[0-9]{9}') and b.org<>'t000000000'
           and upper(trim(b.city))=s.city and length(trim(b.provider))>0
           and s.setting='both' and s.negotiated_type='negotiated' and s.negotiation_arrangement='ffs'
           and s.modifiers='' and s.billing_class='professional' and s.expires>=date '2027-01-01'
           and s.as_of between date '2025-12-25' and date '2026-12-25'
           and s.cents>=20 and len(p.scope)>0,false)
           and count(distinct (b.org,s.cents)) over(partition by s.county,b.provider,s.city,s.code,s.role)=1 scoped
       from supported s left join billing b using(county,provider_id)
       join places p using(code,role,service_codes)""")
    require(
        q("select count(*)=(select count(*) from supported) from leads").fetchone()[0],
        "Identity multiplicity",
    )
    q("""create temp table wanted as select distinct npi,ein,code,service_codes,scope,cents,expires,
       provider_group_id,rate_group_id,row_number() over() idx from
       (select distinct npi,ein,code,service_codes,scope,cents,expires,provider_group_id,rate_group_id from leads where scoped)""")


def screen(d, tag):
    # Compare every unmodified professional term before specialty, directory or singleton filtering.
    # Separate group IDs by source. The other panel may only veto, never supply a witness.
    q = d.execute
    q(f"""create or replace temp table people as
       select distinct provider_group_id,npi,case when tin_type='ein' and regexp_full_match(tin,'[0-9]{{2}}-?[0-9]{{7}}') then replace(tin,'-','') end ein
       from {tag}providers""")
    q("""create or replace temp table peers as
       select distinct idx,p.provider_group_id,p.ein is distinct from w.ein other_bill,p.npi=w.npi person
       from wanted w join people p using(npi)
       union select distinct idx,p.provider_group_id,false,p.npi=w.npi from wanted w join people p using(ein)""")
    q(f"""create or replace temp table terms as
       select distinct rp.provider_group_id,rate_group_id,billing_code code,service_codes,setting,
        try_cast(expiration_date as date) expires,negotiated_rate * 100 amount,
        coalesce(negotiation_arrangement='ffs' and negotiated_type='negotiated'
         and setting in ('both','outpatient') and billing_code_type in ('HCPCS','CPT')
         and isfinite(negotiated_rate) and negotiated_rate>=0.2 and modifiers=''
         and try_cast(expiration_date as date)>=date '2027-01-01',false) ok
       from {tag}rates join {tag}rate_providers rp using(rate_group_id)
       semi join peers using(provider_group_id)
       where billing_class='professional' and coalesce(modifiers,'')=''
        and (try_cast(expiration_date as date)>=date '2027-01-01' or try_cast(expiration_date as date) is null)
        and billing_code in (select code from wanted)""")
    q(f"""create temp table {tag}check as
        select idx,bool_or(other_bill) multi_bill,
          bool_or(not t.ok or abs(t.amount-w.cents)>=1e-6) conflict,
          bool_or(person and not other_bill and (not t.ok or abs(t.amount-w.cents)>=1e-6)) same_pair,
          bool_or(person and not other_bill and t.ok and abs(t.amount-w.cents)<1e-6
            and t.provider_group_id=w.provider_group_id and t.rate_group_id=w.rate_group_id
            and t.expires=w.expires and t.setting='both' and t.service_codes=w.service_codes) exact_term
        from peers p join wanted w using(idx) join terms t on p.provider_group_id=t.provider_group_id and t.code=w.code
        where not coalesce(regexp_full_match(t.service_codes,'[0-9]{{2}}(,[0-9]{{2}})*'),false)
           or list_has_any(w.scope,string_split(t.service_codes,','))
        group by idx""")


def audit(d):
    targets(d)
    for tag in ("FL066", "FL070"):
        screen(d, tag)
    q = d.execute
    q("""create temp table outcome as select l.*,a.multi_bill,a.same_pair,a.conflict,a.exact_term,
      coalesce(b.multi_bill or b.conflict,false) sibling_conflict,
      coalesce(l.scoped and a.exact_term and not a.conflict and not a.multi_bill,false) local_ok
      from leads l left join wanted using(npi,ein,code,service_codes,scope,cents,expires,provider_group_id,rate_group_id)
      left join FL066check a using(idx) left join FL070check b using(idx)""")
    result = {}
    for key, predicate in {
        "all": "true",
        "explicit_role_pos": "scoped",
        "same_pair_conflict": "same_pair",
        "other_biller": "multi_bill",
        "any_conflict": "conflict",
        "within_panel": "local_ok",
        "cross_panel": "local_ok and not sibling_conflict",
        "office": "local_ok and not sibling_conflict and list_contains(scope,'11') and role='primary' and code='99213'",
    }.items():
        result[key] = (
            q(f"""select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county))
                   from outcome where {predicate}""").fetchone()
        )
    # Conservatively withhold the entire listing/code if even one displayed witness
    # lacks explicit POS, conflicts on another billing path or is not reproduced.
    q("""create temp table strict as
       select plan_id,county,code,count(*) links,
          count(distinct ein) billers,
          bool_or(role='primary' and list_contains(scope,'11')) primary_office
       from outcome group by 1,2,3 having bool_and(local_ok and not sibling_conflict)""")
    rows = q("select * from strict order by plan_id,county,code").fetchall()
    result["strict"] = (sum(r[3] for r in rows), len(rows), len({r[:2] for r in rows}))
    result["strict_99213"] = (
        q("""select coalesce(sum(links),0),count(*),count(distinct(plan_id,county))
      from strict where code='99213' and primary_office""").fetchone()
    )
    return {
        "counts": result,
        "strict_projection_sha256": hashlib.sha256(
            json.dumps(rows, separators=(",", ":")).encode()
        ).hexdigest(),
        "potential_by_county": q(
            """select county,count(distinct plan_id),count(*) from strict group by 1 order by 1"""
        ).fetchall(),
    }


def main():
    with (
        reservation(0),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "640MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        size = inputs(d)
        print(
            json.dumps(
                {
                    "source": NETWORKS["FL066"][4],
                    "verified_gains": 0,
                    "compressed_bytes": size,
                    "scope": "Historical screening only. Alternative panel is a veto only. Separate plan routing, raw conditions, site and participation review required.",
                    "columns": ["links", "plan_county_codes", "listings"],
                    **audit(d),
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
