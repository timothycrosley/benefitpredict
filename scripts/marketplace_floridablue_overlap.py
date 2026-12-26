"""Check universal Florida Blue outpatient professional terms without changing data.

Replay on each build after producing supported rows and before accepting them.
The caller supplies independently validated pins for a new evidence snapshot.
"""

import json
from pathlib import Path

import duckdb

from scripts.marketplace_floridablue_rates import PANELS
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

BASE = ROOT / "reports/national-discovery/floridablue-verification-_n_nfl41"
# First digest covers directory-supported rows, second covers all normalized terms.
PINS = {
    "BCR": (
        "e6f4c485a1870194f2852755c020d543c6becc1fe234715435b6bbfd35168bd9",
        "f04adeedfccbce914844cf64594b4b6f00a922cab65798d302ad9edea92d097b",
    ),
    "IBO": (
        "d35b646bcccedc93d0d7f1530b114991d74a2ee2ad2c0640a7cbcd623ddaa4f5",
        "52138d76ebe35613a593711a626e7f7b0617ca28c56eeeafb35c76a20489a651",
    ),
    "MBI": (
        "435e84871c08300269a38b825b7bd79b32cffa69e43426a83e8a571415a73bcf",
        "b4432a8b50f7c98f18e49fc7791377d35acca7ab8c49023afea430259b28f4e5",
    ),
}


def screen(d):
    """Require one identically priced active schedule across the billing organization."""
    q = d.execute
    q("""create or replace temp table fl_eins as
        select distinct npi,provider_group_id,replace(tin,'-','') ein
        from providers where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')""")
    q("""create or replace temp table fl_claims as
        select s.plan_id,s.county,s.npi,s.code,s.role,s.provider_group_id,s.rate_group_id,
               s.cents,p.ein,v.provider,v.city
        from supported s left join fl_eins p using(npi,provider_group_id)
        left join published v using(county,provider_id)
        where s.service_codes='CSTM-00' and s.setting='both'""")
    n = q("select count(*) from supported").fetchone()[0]
    require(
        n > 0
        and q("select count(*) from fl_claims").fetchone()[0] == n
        and not q("""select 1 from fl_claims where ein is null or nullif(trim(provider),'') is null
         or nullif(trim(city),'') is null or cents is null or cents<20 limit 1""").fetchone(),
        "Missing or ambiguous Florida billing identity",
    )
    require(
        not q("""select 1 from fl_claims group by plan_id,county,provider,city,role,code
         having count(distinct ein)>1 or count(distinct cents)>1 limit 1""").fetchone(),
        "Conflicting displayed Florida practice",
    )
    # CSTM-00 is universal. Do not filter a specific POS, rate group, NPI or
    # payment amount before comparing every active rate at the same EIN.
    q("""create or replace temp table fl_terms as
        with wanted as (select distinct ein,code from fl_claims),
        memberships as (select distinct ein,provider_group_id from fl_eins),
        active as (select rate_group_id,billing_code as code,negotiated_rate,
            service_codes,setting,try_strptime(expiration_date,['%Y-%m-%d','%m/%d/%Y']) as expires
            from rates where billing_class='professional' and negotiated_type='negotiated'
            and negotiation_arrangement='ffs' and modifiers='' and setting in ('both','outpatient')
            and billing_code_type in ('HCPCS','CPT'))
        select w.*,provider_group_id,rate_group_id,negotiated_rate,service_codes,setting,expires
        from wanted w join memberships using(ein)
        join rate_providers using(provider_group_id) join active using(rate_group_id,code)
        where expires is null or expires>=date '2027-01-01'""")
    require(
        not q("""from fl_claims anti join
        (from fl_terms where setting='both' and service_codes='CSTM-00')
        using(ein,code,provider_group_id,rate_group_id) limit 1""").fetchone(),
        "Missing universal Florida term",
    )
    conflicts = q("""select count(*) from (
        select ein,code,cents from (select distinct ein,code,cents from fl_claims)
        join fl_terms using(ein,code) group by all
        having not bool_and(coalesce(expires is not null and negotiated_rate>0
            and isfinite(negotiated_rate) and abs(negotiated_rate*100-cents)<0.0000001,false)))""").fetchone()[
        0
    ]
    require(
        conflicts == 0, f"Conflicting Florida billing terms for {conflicts} amounts"
    )
    links, pairs, units, amounts = q("""select count(*),count(distinct(plan_id,county)),
       count(distinct(plan_id,county,code)),count(distinct(ein,code)) from fl_claims""").fetchone()
    return {"links": links, "pairs": pairs, "units": units, "amounts": amounts}


def checked(path, sha):
    require(hashfile(path) == sha, "Florida source changed: " + path.name)
    return path


def audit(folder=BASE, pins=PINS):
    results = {}
    require(set(pins) == set(PANELS), "Incomplete Florida Blue panel set")
    for tag, (review_pin, terms_pin) in pins.items():
        review = json.loads(
            checked(Path(folder) / (tag + "-evidence.json"), review_pin).read_bytes()
        )
        source = Path(review["source"])
        terms = json.loads(checked(source / "evidence.json", terms_pin).read_bytes())
        _, header, _, network, digest = PANELS[tag]
        require(
            terms["inputs"]["digest"] == digest == review["sha256"]
            and review["network"] == network
            and terms["inputs"]["network"] == header,
            "Wrong Florida Blue panel",
        )
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "460MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            for name in ("providers", "rate_providers", "rates"):
                f = name + ".parquet"
                d.read_parquet(checked(source / f, terms["hashes"][f])).create_view(
                    name
                )
            f = tag + "-supported.parquet"
            d.read_parquet(checked(Path(folder) / f, review["files"][f])).create_view(
                "supported"
            )
            d.read_parquet(
                checked(
                    Path(review["stage"]) / "providers.parquet",
                    review["candidate"]["providers.parquet"],
                )
            ).create_view("published")
            results[tag] = screen(d)
    return results


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True))
