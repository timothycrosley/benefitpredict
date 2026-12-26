"""Screen missing basket rules against retained professional terms without price credit."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_roster import wa
from scripts.marketplace_basket import basket
from scripts.marketplace_rate_overlap import load_panel, manifest
from scripts.marketplace_rate_subset import PARENT
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

SITES = {
    "99282": "23",
    "99283": "23",
    "99284": "23",
    "99285": "23",
    "S9083": "20",
    "G0108": "11",
    "99406": "11",
}
PINS = "c0819562893546a783aeff0f106a0601162a0a9dea648d1da310179826eb3150"


def unhandled():
    return {
        c
        for c, *_ in basket()
        if not c.startswith("MS-DRG-")
        and not wa.rules("CPT" if c.isdigit() else "HCPCS", c)
    }


def screen(d):
    # Preserve every overlapping price, including rows grouped with other settings.
    d.execute(
        "create temp table scope as select unnest(?) code,unnest(?) pos",
        [list(SITES), list(SITES.values())],
    )
    d.execute("""create temp table candidates as select r.rate_group_id,s.code,s.pos,
        negotiated_rate,service_codes,setting,expiration_date
        from rates r join scope s on r.billing_code=s.code
        where billing_class='professional' and negotiation_arrangement='ffs'
          and negotiated_type='negotiated' and setting in ('both','outpatient')
          and modifiers='' and billing_code_type in ('CPT','HCPCS')
          and try_strptime(expiration_date,['%m/%d/%Y','%Y-%m-%d'])>=date '2027-01-01'
          and (list_contains(string_split(service_codes,','),s.pos) or
              coalesce(service_codes,'') in ('','00','CSTM-00'))""")
    d.execute("""create temp table term_links as
       select npi,'t'||replace(tin,'-','') org,provider_group_id,c.*
       from providers semi join labels using(provider_group_id)
       join rate_providers using(provider_group_id) join candidates c using(rate_group_id)
       where tin_type='ein' and regexp_full_match(replace(tin,'-',''),'[0-9]{9}')
       and replace(tin,'-','')!='000000000'""")
    d.execute("""create temp table consistent as
       select npi,org,code,pos,min(negotiated_rate) amount
       from term_links group by all
       having count(negotiated_rate)=count(*) and count(distinct negotiated_rate)=1
       and min(negotiated_rate)>=0.20 and bool_and(isfinite(negotiated_rate))
       and bool_and(abs(round(negotiated_rate*100)-negotiated_rate*100)<1e-7)
       and bool_or(service_codes=pos and setting='outpatient')""")
    return d.execute("""with terms as (
         select code,count(distinct rate_group_id) rate_groups,count(distinct (npi,org)) pairs from term_links group by all
       ), clear as (select code,count(*) consistent_pairs from consistent group by code),
       held as (
         select c.code,count(distinct (s.plan_id,s.county)) primary_site_listings
         from consistent c join (select distinct plan_id,county,npi,org from decisions
           semi join safe using(plan_id,county,provider,city,role,code,cents,service_codes)
           semi join retained using(plan_id,county,provider,city,role,code,cents,service_codes)
           where role='primary' and agrees) s using(npi,org)
         where c.code='99406' group by c.code)
       select code,pos,coalesce(rate_groups,0),coalesce(pairs,0),coalesce(consistent_pairs,0),coalesce(primary_site_listings,0)
       from scope left join terms using(code) left join clear using(code) left join held using(code) order by code""").fetchall()


def audit():
    require(unhandled() == set(SITES), "Review changed service rules")
    path = PARENT / "manifest.json"
    require(hashfile(path) == PINS, "Parent drift")
    prior = json.loads(path.read_bytes())
    results = []
    for k, info in manifest()["regional_reviews"].items():
        if k not in prior["overlap_review"]:
            continue
        file = PARENT / k[:2] / "participation.parquet"
        require(
            hashfile(file) == prior["states"][k[:2]]["sha256"], "Participation drift"
        )
        digest = prior["overlap_review"][k]["digest"]
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1800MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            load_panel(d, k, info)
            d.execute(
                "create temp table retained as from read_parquet(?) where network=? and source_sha=? and disclosure_level='product'",
                [str(file), info["network"], digest],
            )
            for code, pos, groups, pairs, clear, sites in screen(d):
                results.append(
                    {
                        "panel": k,
                        "network": info["network"],
                        "digest": digest,
                        "code": code,
                        "pos": pos,
                        "rate_groups": groups,
                        "billing_pairs": pairs,
                        "single_amount_pairs": clear,
                        "primary_site_leads": sites,
                    }
                )
    require(len(results) == 27 * 7, "Missing review")
    return {
        "credit": 0,
        "limitations": "Panel-specific counts overlap across shared disclosures. No confirmed service delivery or facility location. Office links only indicate other primary services at these sites.",
        "rows": results,
    }


def summary():
    from scripts.wa_storage import ROOT

    file = ROOT / "reports/national-discovery/basket-rules-pj17u7w5/held.json"
    digest = hashfile(file)
    require(
        digest == "8132a05ce1dda03d0dc88b347a54c59597f18917e63a8ad29e235e3d866fd8cb",
        "Changed basket screen",
    )
    data = json.loads(file.read_bytes())
    require(unhandled() == set(SITES) and data["credit"] == 0, "Recheck service rules")
    rows = data.pop("rows")
    data["sha256"] = digest
    data["codes"] = {}
    for code, pos in SITES.items():
        group = [r for r in rows if r["code"] == code and r["pos"] == pos]
        require(
            len(group) == len({r["panel"] for r in group}) == 27, "Incomplete panel set"
        )
        data["codes"][code] = {
            "pos": pos,
            "panels_with_single_amount": sum(
                r["single_amount_pairs"] > 0 for r in group
            ),
            "primary_site_leads": sum(r["primary_site_leads"] for r in group),
        }
    return data


def site_reviews(db):
    """Keep source-specific leads separate from national service coverage."""
    from scripts.marketplace_mo_ed import review
    from scripts.marketplace_urgent_sites import proof

    ed = review()
    urgent = proof()
    records = ed["records"]
    keys = {(r["plan_id"], r["county"], r["network"]) for r in records}
    listings = {
        (p, c, n): count
        for p, c, n, count in db.execute(
            "select canonical_plan,county,network,current_services from current_basket where state='MO' and county='29039'"
        )
    }
    require(
        len(keys) == len(records)
        and keys <= listings.keys()
        and all(r["credit"] == 0 for r in records),
        "ED scope mismatch",
    )
    require(urgent["credit"] == 0, "Unapproved site")
    return {
        "99283": {
            "credit": 0,
            "market": "MO",
            "plan_counties": len(keys),
            "without_service": sum(listings[k] == 0 for k in keys),
            "manifest_sha": ed["manifest_sha"],
            "scope": ed["scope"],
            "review": "scripts.marketplace_mo_ed.review",
        },
        "S9083": {
            "credit": 0,
            "raw_projection_sha": urgent["raw_projection_sha"],
            "scope": urgent["scope"],
            "holds": {
                "FL": "Inactive billing entity",
                "TX": "Pediatric scope and unresolved tier",
            },
            "review": "scripts.marketplace_urgent_sites.proof",
        },
    }


if __name__ == "__main__":
    result = audit()
    with reservation(2_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="basket-rules-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        path = out / "held.json"
        path.write_text(json.dumps(result, indent=2))
        print(path, hashfile(path))
