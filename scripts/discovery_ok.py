"""CommunityCare Oklahoma. Check the direct HMO file against directory and practice evidence."""

import csv
import json
import re
from collections import defaultdict
from zipfile import ZipFile

from scripts.broad_roster import ROLES, wa
from scripts.discovery_ky import digest, require

PAGE = "https://www.ccok.com/Price-Transparency/Machine-Readable/"
PAGE_SHA = "cc1570d9c8291fce8bbe7a28fa7a489540fa6168947916cad5f1dbc5abe1aaea"
FILE = "https://regpricing.ccok.com/2026-12-06_communitycare-of-oklahoma_hmo-individual_in-network-rates.zip"
SHA = "7822c1d8e91b8e6ec4b250055bc6212cf2565e4748f568e51b6979951e1e13cd"
PARQUET = {
    "practices": "37e5993479c2669e455559898c8690da467f91219b2d2ef4cd8c4db083b7e5be",
    "providers": "b07041220ce805dd7995888ebad4a927b507e7639d38993674f7864a4d3c1081",
    "rate_providers": "c2a62e2e5a313357320d9fb61a3f1ebe831b9e5f95aa4e42950a7b112cbd5ded",
    "rates": "d21dd2d9400ec675e777101fefeb7bd8c4d734b770db741ce40bc0d9a5970712",
}
CODES = (
    "99203",
    "99213",
    "99214",
    "99395",
    "93000",
    "90837",
    "90834",
    "90791",
    "90847",
    "12001",
    "11402",
    "11102",
    "69210",
    "17000",
    "20610",
)


def triples(refs):
    found = set()
    for ref in refs:
        require(
            ref["network_name"] == ["CommunityCare Network"],
            "Check more specific network",
        )
        (group,) = ref["provider_groups"]
        (npi,) = group["npi"]
        tin = group["tin"]
        require(
            tin["type"] == "ein" and re.fullmatch("[0-9]{9}", tin["value"]),
            "Unexpected TIN",
        )
        found.add((ref["provider_group_id"], tin["value"], str(npi)))
    require(
        len(found) == len(refs) == len({x[0] for x in found}),
        "Ambiguous billing reference",
    )
    return found


def check_source(db, root, folder):
    notice = folder / "files.html"
    require(
        digest(notice) == PAGE_SHA
        and f'href="{FILE}" target="_blank">HMO Individual</a>' in notice.read_text(),
        "Changed disclosure",
    )
    path = root / "archive/blobs" / SHA[:2] / (SHA + ".zip")
    require(path.stat().st_size == 166845416, "Changed archive length")
    with ZipFile(path) as z:
        (member,) = z.namelist()
        with z.open(member) as f:
            header, sep, _ = f.read(750000).partition(b'"in_network"')
    require(sep, "Expected references before rates")
    raw = json.loads(header.rstrip().rstrip(b",") + b"}")
    require(
        (
            raw["plan_id_type"],
            raw["plan_market_type"],
            raw["plan_name"],
            raw["last_updated_on"],
        )
        == ("ein", "individual", "HMO", "2026-12-07"),
        "Changed scope",
    )
    groups = triples(raw["provider_references"])
    require(
        len(groups) == 1378
        and groups
        == set(
            db.execute(
                "select provider_group_id,tin,npi from providers where length(trim(business_name))>2"
            ).fetchall()
        ),
        "Changed normalized billing groups",
    )
    return len(groups)


def eligible(db):
    db.execute(
        """create temp table terms as
        with targets as (
            select rate_group_id,billing_code as code,round(negotiated_rate*100)::bigint cents
            from rates where billing_code_type='CPT' and billing_code in (from unnest(?))
            and billing_class='professional' and negotiated_type='fee schedule' and modifiers='' and service_codes=''
            and isfinite(negotiated_rate) and negotiated_rate>=0.20 and abs(negotiated_rate*100-round(negotiated_rate*100))<1e-7)
        select distinct provider_group_id,org,npi,code,cents
        from (select distinct provider_group_id,'t'||tin as org,npi from providers)
        join rate_providers using(provider_group_id) join targets using(rate_group_id)
        qualify min(cents) over(partition by org,code)=max(cents) over(partition by org,code)""",
        [list(CODES)],
    )


def leads(db, root, folder):
    base = root / "normalized/national-20261220" / SHA
    for name, sha in PARQUET.items():
        path = (
            root / "compact/national-practices-20261220-both/OK" / (SHA + ".parquet")
            if name == "practices"
            else base / (name + ".parquet")
        )
        require(digest(path) == sha, "Changed " + name)
        db.read_parquet(str(path)).create_view(name)
    groups = check_source(db, root, folder)
    eligible(db)
    db.execute("create temp table allowed(code varchar,role varchar,prefix varchar)")
    db.executemany(
        "insert into allowed values (?,?,?)",
        [
            (c, r, p)
            for c in CODES
            for r, m, _ in wa.rules("CPT", c)
            if m == ""
            for p in ROLES[r]
        ],
    )
    db.execute("""create temp table checked as
        with compact as (
          select distinct org,county,upper(trim(city)) as city,code,role,cents
          from practices where modifier='' and basis='fee schedule'
          qualify min(cents) over(partition by org,county,code,role)=max(cents) over(partition by org,county,code,role)
        ), exact as (
          select network,npi,org,county,city,code,role,cents,unnest(string_split(tax,' ')) specialty
          from local join terms using(npi) join compact using(org,county,city,code,cents)
          where entity='INDIVIDUAL'
        )
        select distinct network,npi,org,county,city,code,role,cents from exact join allowed using(code,role)
        where starts_with(specialty,prefix)""")
    rows = [
        {
            "network": k,
            "fips": county,
            "code": code,
            "role": role,
            "npis": n,
            "billing_ids": m,
        }
        for k, county, code, role, n, m in db.execute("""select network,county,code,role,count(distinct npi),count(distinct org)
        from checked group by all order by 1,2,3,4""").fetchall()
    ]
    return {
        "terms": "CPT professional fee schedule, blank service_codes and modifiers, unique cents per billing ID and code",
        "status": "hold_generic_network_missing_settings_and_expiry",
        "disclosure": [PAGE, PAGE_SHA],
        "archive": [FILE, SHA],
        "normalized": PARQUET,
        "exact_typed_triples": groups,
        "codes": CODES,
        "leads": rows,
    }


TERMS_SHA = "8a809cbc4690027822f7b32a7523fd3f2e3d898f268cb82f3b4232e2e25c289c"


def private_rows(db, folder, panels, dates):
    """Keep one row per plan, county, code, role, group, NPI and amount."""
    require(
        digest(folder / "terms.json") == TERMS_SHA and dates == {"2026-12-03": 6100},
        "Require reviewed raw terms and dates",
    )
    rows = db.execute("""select network,county,code,role,provider_group_id,npi,cents,
            list(distinct city order by city),list(distinct postal order by postal)
        from checked join terms using(npi,org,code,cents)
        join local using(network,npi,county,city)
        where entity='INDIVIDUAL' group by all order by 1,2,3,4,5,6,7""").fetchall()
    links = {k: sorted(p["plans"]) for k, p in panels.items()}
    affiliations = defaultdict(set)
    for k, npi in db.execute(
        "select distinct network,npi from local where entity='INDIVIDUAL'"
    ).fetchall():
        affiliations[npi].add(k)
    with (folder / "verified.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            (
                "network",
                "plan_id",
                "county",
                "code",
                "role",
                "provider_group_id",
                "npi",
                "cents",
                "state",
                "city",
                "postal",
                "address_match",
                "directory_date",
                "year",
                "directory_tier",
                "other_local_panels",
                "tin_type",
                "group_proof",
                "code_type",
                "code_version",
                "arrangement",
                "billing_class",
                "basis",
                "setting",
                "expires",
                "modifier",
                "service_code",
                "restriction",
            )
        )
        for network, county, code, role, gid, npi, cents, cities, postals in rows:
            require(len(cities) == 1 and len(postals) == 1, "Ambiguous address")
            for pid in links[network]:
                restriction = "individual_hmo_generic_network"
                if network == "OKN004":
                    restriction += "|dpc_terms_pending"
                if pid == "98905OK0340005":
                    restriction += "|ascenson_spelling"
                writer.writerow(
                    (
                        network,
                        pid,
                        county,
                        code,
                        role,
                        gid,
                        npi,
                        cents,
                        "OK",
                        cities[0],
                        postals[0],
                        "npi_state_city_zip",
                        "2026-12-03",
                        2027,
                        "PREFFERED",
                        "|".join(sorted(affiliations[npi] - {network})),
                        "ein",
                        "raw_group_ein_npi",
                        "CPT",
                        "2023",
                        "ffs",
                        "professional",
                        "fee schedule",
                        "outpatient",
                        "9999-12-31",
                        "",
                        "",
                        restriction,
                    )
                )
