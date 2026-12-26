"""Private Ambetter expanded basket audit. Never writes a release or inventory.

For another state pin its normalized evidence, digest-specific broad roster
and prices, and state release. Use its exact panel key and local catalog.
Only extend the specialty allowlist after clinical review. A PREFERRED
directory listing is participation evidence, not proof of service delivery.
"""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_roster import ROLES, wa
from scripts.marketplace_ambetter_ky_expand import network_match, panel_label
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_bcbstx_verify import terms
from scripts.marketplace_rate_overlap import manifest
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PINS = {
    "IA": (
        "5fed84f3eeb8d2951e3e4ef518119874867d6019dd94abac1122e545d24d1b83",
        "5edbfc7f1f5d47ec4f3374d82746a8c56dc3474e34f413aaa01270889fb8214a",
        "f981db29bec50e3f9503490b2066aab08f3b1f5bd6a7ffd73bd3c2e4d7d5ee95",
        "1fba9de0ca3846b9740dd884c3ab26c90eebfb5d64e0bc97c2ae221eb5a08042",
        "c192b4e33f3402b7b5e35a53fe1fbe4a4475c6891998a15f65512defefe4bf21",
    ),
    "OH": (
        "8cef3cafa3f287d822dfa902b378b264933d3483959ff3682a0970e07405e65e",
        "b0136ad0af258a0a225ecc1f015f1f3e814b1ceff7c8090d7bcaf3f342aa02f7",
        "795d644bdd8cf00935d6a95cd5c4c27bac17e5f9b540a184f3dfa4da5f05a9b2",
        "dcbcd0b9f80a5629f11284b49d7ea3581a276483e2b1d6d8bcda8d95f4e3bbf4",
        "bde8ccca7678e93e2aa731152e7f007d2ac2bca50bf5ce28d3c06bb367b0a2af",
    ),
}
# Conservative clinician roles. Keep equipment, age-restricted services,
# specific procedures and vaccine codes requiring currency review separate.
SPECIALTY = {
    "90839": ("101Y", "1041C", "103T", "2084P"),
    "98940": ("111N",),
    "98942": ("111N",),
}


def uniform(d):
    # Include every group carrying the panel, before selecting the eligible
    # labels, matching providers, restricting POS or validating singletons.
    d.execute("""create temp table uniform as
    select billing_code code,min(negotiated_rate)*100 price
    from rates join rate_providers using(rate_group_id)
    semi join labels using(provider_group_id)
    where billing_class='professional' and negotiation_arrangement='ffs'
    and negotiated_type='negotiated' and setting in ('both','outpatient')
    and billing_code_type in ('CPT','HCPCS') and coalesce(modifiers,'')=''
    and (coalesce(service_codes,'')='' or list_contains(string_split(replace(service_codes,' ',''),','),'11'))
    and (expiration_date is null or expiration_date>=date '2027-01-01')
    group by billing_code having count(distinct negotiated_rate)=1 and count(negotiated_rate)=count(*)
    and min(negotiated_rate)>0""")


def load(d, key):
    info = manifest()["regional_reviews"][key]
    folder = Path(info["folder"])
    pins = {}

    def check(path, digest):
        require(hashfile(path) == digest, f"Drift {path}")
        pins[str(path)] = digest
        return path

    def meta(base, pin):
        return json.loads(check(base / "evidence.json", pin).read_bytes())

    e = meta(folder, info["sha256"])
    sha = e["sha256"]
    src = Path(e["source"])
    directory = Path(e["directory"])
    broad = ROOT / "compact/broad-20261223/prices" / sha
    release = ROOT / "staging/broad-20261223/release" / key[:2]
    normalized, roster, prices, providers, published = PINS[key]
    f = meta(src, normalized)
    g = meta(directory, e["directory_hash"])
    require(
        e["state"] == key[:2]
        and info["network"] == e["network"]
        and f["inputs"]["digest"] == sha
        and f["inputs"]["codes"] == codes(),
        "Scope drift",
    )
    require(
        (g["type"], g["year"], g["tier"]) == ("INDIVIDUAL", 2027, "PREFERRED"),
        "Wrong directory",
    )
    for p, tables, files in [
        (src, ["rates", "providers", "rate_providers"], f["hashes"]),
        (directory, ["addresses", "memberships"], g["files"]),
        (folder, ["identity_map", "catalog", "evidence"], e["files"]),
    ]:
        for table in tables:
            filename = table + ".parquet"
            d.read_parquet(check(p / filename, files[filename])).create_view(
                "rawrates" if table == "rates" else table
            )
    d.read_parquet(check(REG / "registry.parquet", e["registry"])).create_view(
        "registry"
    )
    d.read_parquet(check(release / "providers.parquet", providers)).create_view(
        "display"
    )
    d.read_parquet(check(release / "prices.parquet", published)).create_view(
        "published"
    )
    groups = json.loads(
        check(src / "groups.json", f["hashes"]["groups.json"]).read_bytes()
    )
    rows = [
        (int(i), ls, network_match(key, ls))
        for i, ls in groups.items()
        if panel_label(key) in ls
    ]
    require(rows and any(r[2] for r in rows), "No product groups")
    d.execute(
        "create table labels as select unnest(?) provider_group_id,unnest(?) network_labels,unnest(?) eligible",
        list(zip(*rows)),
    )
    d.execute(
        """create table broad as select county,city,org,practice,id,code,role,cents
      from read_json(?,format='newline_delimited',columns={id:'INTEGER',county:'VARCHAR',org:'VARCHAR',practice:'VARCHAR',city:'VARCHAR',size:'INTEGER'})
      join read_csv(?,auto_detect=false,header=false,delim='\t',quote='',escape='',columns={'id':'INTEGER','code':'VARCHAR','role':'VARCHAR','modifier':'VARCHAR','basis':'VARCHAR','cents':'BIGINT'}) using(id)
      where basis='negotiated' and modifier is null and code in (from unnest(?))""",
        [
            str(check(broad / "providers.jsonl", roster)),
            str(check(broad / "rates.tsv.gz", prices)),
            codes(),
        ],
    )
    return e, pins


def targets(d, e):
    q = d.execute
    q(
        """create table rates as select * replace(try_strptime(expiration_date,['%m/%d/%Y','%Y-%m-%d'])::date as expiration_date) from rawrates"""
    )
    uniform(d)
    q("create table held(rate_group_id bigint)")
    terms(d)
    rules = [
        (code, role)
        for code in codes()
        for role, mod, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code)
        if mod == "" and tuple(places) == ("11",)
    ]
    q("create table office as select unnest(?) code,unnest(?) role", list(zip(*rules)))
    q("""create table eligible as select a.*,provider_group_id,network_labels
    from applicable a join office using(code,role) join uniform using(code)
    join rate_providers using(rate_group_id) join labels using(provider_group_id)
    where eligible and service_codes='11' and abs(price-cents)<1e-7""")
    q(
        """create table target as with clean as (
      select *,count(distinct org) over(partition by county,upper(trim(city)),upper(trim(provider))) n
      from identity_map)
    select distinct i.provider_id,i.provider,p.provider_id release_id,network,county,city,org,code,role,b.cents,b.practice,b.id roster_id,snapshot
    from (select * replace(cents[1] as cents) from published where network=? and sources=[?] and basis='negotiated'
      and modifier='' and len(cents)=1 and snapshot=?::date) p
    join display using(county,provider_id)
    join (select * from clean where n=1) i using(county,city,provider)
    join broad b using(county,city,org,code,role,cents)
    semi join eligible using(code,role,cents)
    qualify count(distinct org) over(partition by county,p.provider_id)=1""",
        [e["network"], e["sha256"], e["inputs"][1]],
    )


def verify(d, e):
    q = d.execute
    q("""create table billers as select distinct npi,provider_group_id,'t'||replace(tin,'-','') org,business_name
    from providers semi join eligible using(provider_group_id)
    where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}') and regexp_full_match(npi,'1[0-9]{9}')""")
    q(
        """create table local as select distinct npi,provider_group_id,org,business_name,county,upper(trim(city)) city,postal,
       unnest(string_split(tax,' ')) specialty from billers join registry using(npi)
       where kind='1' and state=? and county is not null and regexp_full_match(postal,'[0-9]{5}')""",
        [e["state"]],
    )
    prefixes = [
        (r, p)
        for (r,) in q("select distinct role from eligible").fetchall()
        for p in ROLES[r]
    ]
    q(
        "create table allowed as select unnest(?) role,unnest(?) prefix",
        list(zip(*prefixes)),
    )
    q("""create table qualified as select distinct * exclude(prefix)
        from local join allowed on starts_with(specialty,prefix)""")
    q("""create table clinicians as select distinct * from qualified join target using(county,city,role,org)
       join eligible using(provider_group_id,role,code,cents)""")
    q(
        """create table listed as select distinct npi,city,postal,plan_id,street,suite,as_of,shard
       from addresses join memberships using(plan_set) semi join clinicians using(npi,city,postal)
       where state=? and as_of between date '2025-12-25' and date '2026-12-25' and trim(street)<>''
       qualify count(distinct (street,suite)) over(partition by npi,city,postal,plan_id)=1""",
        [e["state"]],
    )
    q(
        "create table specialties as select unnest(?) code,unnest(?) specific",
        list(zip(*[(c, s) for c, ls in SPECIALTY.items() for s in ls])),
    )
    names = [
        (s, wa.web.tidy_name(s) or "")
        for (s,) in q(
            "select business_name from clinicians union select practice from clinicians"
        ).fetchall()
        if s
    ]
    q("create table names as select unnest(?) raw,unnest(?) tidy", list(zip(*names)))
    q(
        """create table checked as select ? state,? source_sha,'product' disclosure_level,'negotiated' basis,
       'professional' billing_class,'ffs' arrangement,'outpatient' setting,'PREFERRED' tier,2027 as year,'' modifiers,0 credit,
       c.*,l.* exclude(npi,city,postal),a.name,
       case when specific is null then 'service review'
         when upper(trim(bn.tidy)) is distinct from upper(trim(provider)) or coalesce(trim(business_name),'')=''
           or upper(trim(pn.tidy)) is distinct from upper(trim(provider)) then 'billing name review'
         else 'service capability unconfirmed' end status
       from clinicians c join listed l using(npi,city,postal) join catalog a using(plan_id,county,network)
       left join names bn on c.business_name=bn.raw left join names pn on c.practice=pn.raw left join specialties s on s.code=c.code and starts_with(c.specialty,s.specific)
       anti join evidence old on old.network=c.network and old.county=c.county and old.code=c.code and old.plan_id=l.plan_id
       qualify row_number() over(partition by l.plan_id,c.county,c.code,c.org,c.role,c.cents
       order by (s.specific is not null and upper(trim(bn.tidy))=upper(trim(c.provider)) and upper(trim(pn.tidy))=upper(trim(c.provider))) desc,as_of desc,npi,rate_group_id,provider_group_id,specialty,shard,roster_id,business_name)=1""",
        [e["state"], e["sha256"]],
    )
    require(q("select count(*) from checked").fetchone()[0] > 0, "Empty panel")
    return q(
        """select code,count(distinct(plan_id,county)),count(distinct(plan_id,county)) filter(status='service capability unconfirmed'),count(*) from checked group by code order by code"""
    ).fetchall()


def run(out=None):
    report = {
        "scope": "Private historical product inference only. No delivery, patient estimate, current contract or direct coverage credit. Review specialty, equipment, age and code applicability for held rows.",
        "panels": {},
        "credit": 0,
        "limits": "No service capability inferred from professional specialty. No admission until exact services are corroborated. 90839 crisis care and region-specific spinal adjustment availability remain unproven.",
        "organization_review": {
            "checked": "2026-12-25",
            "scope": "General chiropractic care only, no exact procedure or region evidence",
            "sources": [
                "https://www.integratedmedicineofiowa.com/combining-chiropractic-rehab-medical-care-is-best-for-our-patients/",
                "https://ohclinics.com/",
            ],
        },
    }
    for key in PINS:
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "620MB",
                "temp_directory": "",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d:
            e, pins = load(d, key)
            targets(d, e)
            counts = verify(d, e)
            print(key, counts, flush=True)
            entry = {
                "columns": ["code", "units", "specialty_name_matches", "links"],
                "counts": counts,
                "inputs": pins,
                "url": e["url"],
                "source": e["sha256"],
            }
            report["panels"][key] = entry
            if out:
                path = out / (key + ".parquet")
                d.execute(
                    "copy (from checked order by all) to ? (compression zstd)",
                    [str(path)],
                )
                entry["sha256"] = hashfile(path)
    if out:
        path = out / "manifest.json"
        path.write_text(json.dumps(report, indent=2))
        print(path, hashfile(path))
    return report


if __name__ == "__main__":
    with reservation(20_000_000) as root:
        run(
            Path(
                tempfile.mkdtemp(
                    prefix="ambetter-office-",
                    dir=data_directory(root / "reports/national-discovery"),
                )
            )
        )

REPORT = ROOT / "reports/national-discovery/ambetter-office-ejbyz66a"
PIN = "35c5847c1f57b28f4a2f74893a6a32fe49135034f1305830128956a2a6d5c63c"


def apply(db, folder=REPORT):
    """Load only the held private browser table. Does not change coverage."""
    folder = Path(folder)
    path = folder / "manifest.json"
    require(hashfile(path) == PIN, "Review drift")
    report = json.loads(path.read_bytes())
    require(
        report["credit"] == 0 and report["panels"].keys() == PINS.keys(),
        "Unexpected panel",
    )
    rows = []
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "160MB", "temp_directory": ""}
    ) as d:
        for key, info in report["panels"].items():
            f = folder / (key + ".parquet")
            require(hashfile(f) == info["sha256"], "Office links changed")
            d.read_parquet(f).create_view("links", replace=True)
            data = d.execute(
                """select state,county,plan_id,network,code,org,status,source_sha,to_json(l),credit
            from links l where state=? and source_sha=? and credit=0
            and billing_class='professional' and service_codes='11' and tier='PREFERRED'
            and year=2027 and setting='outpatient' and modifiers='' and expires>=date '2027-01-01'""",
                [key, info["source"]],
            ).fetchall()
            require(
                len(data) == sum(rec[3] for rec in info["counts"]), "Coverage drift"
            )
            rows.extend(data)
    db.execute("""create table if not exists held_ambetter_office(
      state,county,plan,network,code,org,status,sha,evidence,credit check(credit=0),
      primary key(state,county,plan,network,code,org)) without rowid""")
    db.execute("delete from held_ambetter_office")
    db.executemany("insert into held_ambetter_office values(?,?,?,?,?,?,?,?,?,?)", rows)
    return {
        "proof": PIN,
        "held_links": len(rows),
        "held_units": len({r[:5] for r in rows}),
        "held_listings": len({r[:3] for r in rows}),
        "new_services": 0,
        "new_listings": 0,
    }
