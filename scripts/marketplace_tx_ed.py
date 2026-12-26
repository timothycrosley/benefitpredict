"""Private, held Texas 29418 emergency clinician lead screen. No inventory writes."""

import csv
import gzip
import hashlib
import io
import json
import os
import sys
import tempfile
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

import duckdb

from scripts.marketplace_bcbstx_distance import DAC, DAC_SHA, Hashed, name
from scripts.national_address import street_keys
from scripts.national_registry import REG
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

D = ROOT / "reports/national-discovery"
DIR = D / "ambetter-directory-dcj47l_y"
SHA = "cd585e772e5f55983cd6acd67740f07b9e62002b1537ce27b8aea63c83d4c633"
SRC = (
    ROOT
    / "normalized/national-coverage/ambetter/c9db40ae597588ba7e4acddb9c6f7dc638ed1cb3a172097b98cb3d17248de7f2"
    / SHA
)
NET = "5862a5665da239ecc750"
FILES = {
    "catalog": (
        D / "ambetter-tx-sites-t0q34tk5/catalog.parquet",
        "d414c8bda99f41073b3c8c089481ccec72697096fca311985b15b190c3e812bc",
    ),
    "hospitals": (
        D / "hospital-counties-vsna9bvi/matches.parquet",
        "4e9f030f1ad93a42d143b8523008485b178611ec07e8ea4d0f9d68629d9ffae9",
    ),
    "addresses": (
        DIR / "addresses.parquet",
        "67a875bf5715d0d94a40e8d63122447aa1dd7188a8e698450cd3ec826a20b1e6",
    ),
    "memberships": (
        DIR / "memberships.parquet",
        "4376568d7c538a84824782d63baa2ce98417f015492e7c461a7d850348e9573d",
    ),
    "providers": (
        SRC / "providers.parquet",
        "4cb5fe77238c7fb6d39319af6bc3611469ced7b467e31ab3165498b51a293214",
    ),
    "rates": (
        SRC / "rates.parquet",
        "475fcffdf1286427531372490f378a6a6f636c1ad431552f44961cbbeef4463b",
    ),
    "links": (
        SRC / "rate_providers.parquet",
        "5bd08ee6379969126e41922cacafa712281f085cec178d6aec18c72c917e1aad",
    ),
    "labels": (
        SRC / "groups.json",
        "9da237f4cbafb1917a5cd7c47b61fcee19e6fc9dc861e7b4e50982d74f9cb4fa",
    ),
    "terms": (
        D / "tx-ambetter-raw-7pn2rxij/terms.csv.gz",
        "44a5d4af0ad8c679987191ed02adf991859fa58b108715ae27dc5546d44eaf48",
    ),
    "dac": (
        D / "ambetter-distance-dac-dnpjvk3m/data.json.gz",
        "b238466f57be9f169463b6ee17f7fa6ac06f5c50bd99034faa41c2dbf19b9295",
    ),
    "cms": (
        ROOT / "raw/national-coverage/cms/d3bf87c5505155f549d603688414f3c6.csv",
        "ff2a82a7149975fb86348e7f901aa3bcd9f3701e8b0ecd0ab34702df193ff559",
    ),
}


def read(key):
    path, sha = FILES[key]
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == sha, "Changed " + key)
    return raw


def term(r, labels):
    return (
        r["code"] in {"99282", "99283", "99284", "99285"}
        and "Exchange TX" in labels.get(r["gid"], [])
        and (
            r["places"],
            r["kind"],
            r["setting"],
            r["arrangement"],
            r["expires"],
            r["conditions"],
            r["multiplicity"],
            r["exact"],
        )
        == ("23", "negotiated", "outpatient", "ffs", "12/31/9999", "False", "1", "True")
        and int(r["cents"]) >= 20
    )


def same(a, b):
    return bool(
        a
        and b
        and a[0].isdigit()
        and b[0].isdigit()
        and set(street_keys(a)) & set(street_keys(b))
    )


def fullsites(db, cms):
    plans = defaultdict(set)
    for pid, county, network in db.execute(
        "select plan_id,county,network from catalog"
    ).fetchall():
        require(
            network == NET and pid.startswith("29418TX") and county.startswith("48"),
            "Wrong panel",
        )
        plans[pid].add(county)
    require(
        len(plans) == 17 and sum(map(len, plans.values())) == 2567, "Changed listings"
    )
    sets = defaultdict(set)
    for k, p in db.execute("from memberships").fetchall():
        sets[k].add(p)
    site = defaultdict(set)
    for ccn, z, city, street, county in db.execute(
        "select ccn,postal,city,street,county from hospitals where state='TX'"
    ).fetchall():
        if (ccn, z, city, street) in cms:
            site[z, city].add((street, county, ccn))
    loc = defaultdict(set)
    for npi, z, city, street, panel in db.execute(
        """select distinct npi,postal,city,street,plan_set from addresses where state='TX' and as_of=date '2026-12-11' and accepting='accepting' and coalesce(suite,'')=''"""
    ).fetchall():
        if not plans.keys() <= sets[panel]:
            continue
        candidates = {(x, f, c) for x, f, c in site[z, city] if same(street, x)}
        if len(candidates) != 1:
            continue
        x, f, c = candidates.pop()
        if any(f in areas for areas in plans.values()):
            loc[npi].add((z, city, x, f, c))
    return plans, loc


def run(details=False):
    require(
        sum(p.stat().st_size for p, _ in FILES.values()) < 40_000_000,
        "Projection bound",
    )
    with (
        ExitStack() as stack,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "260MB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        for key, (path, _) in FILES.items():
            if path.suffix == ".parquet":
                fd = os.memfd_create(key)
                stack.callback(os.close, fd)
                raw = read(key)
                require(os.write(fd, raw) == len(raw), "Memory image")
                db.read_parquet(f"/proc/self/fd/{fd}").create_view(key)
                del raw
        cms = {
            (r["Facility ID"], r["ZIP Code"], r["City/Town"], r["Address"])
            for r in csv.DictReader(io.StringIO(read("cms").decode("utf-8-sig")))
            if r["State"] == "TX" and r["Emergency Services"] == "Yes"
        }
        plans, loc = fullsites(db, cms)
        labels = json.loads(read("labels"))
        terms = {
            (int(r["gid"]), r["code"], int(r["cents"]))
            for r in csv.DictReader(
                io.StringIO(gzip.decompress(read("terms")).decode())
            )
            if term(r, labels)
        }
        dac = defaultdict(set)
        for n, b, s, z, c, a, u in json.loads(gzip.decompress(read("dac")))["rows"]:
            if s == "TX" and not u and b:
                dac[n, z, c].add((a, b))
        return evaluate(db, plans, loc, terms, dac, details)


def evaluate(db, plans, loc, terms, dac, details=False):
    q = db.execute
    q("""create temp table ed as select distinct provider_group_id,billing_code,negotiated_rate,
  setting,service_codes,negotiation_arrangement,negotiated_type,expiration_date,mult
  from (select *,count(*) over(partition by rate_group_id) mult from rates) join links using(rate_group_id)
  where billing_code_type='CPT' and billing_code in ('99282','99283','99284','99285') and billing_class='professional' and coalesce(modifiers,'')='' and
  (coalesce(service_codes,'') in ('','00','CSTM-00') or list_contains(string_split(service_codes,','),'23'))""")
    q(
        """create temp table persons as select distinct npi::varchar n,provider_group_id,regexp_replace(upper(business_name),'[^A-Z0-9]','','g') b,replace(tin,'-','') ein,tin_type from providers semi join ed using(provider_group_id) where npi::varchar in (select unnest(?))""",
        [list(loc)],
    )
    q(
        """create temp table bills as select distinct provider_group_id,replace(tin,'-','') ein from providers semi join ed using(provider_group_id) where replace(tin,'-','') in (select ein from persons)"""
    )
    rows = q("""with competing as (select distinct n,p.ein,e.billing_code,e.negotiated_rate from persons p join ed e using(provider_group_id)
 union select distinct p.n,p.ein,e.billing_code,e.negotiated_rate from persons p join bills b using(ein) join ed e on e.provider_group_id=b.provider_group_id),
 clean as (select n,billing_code,min(negotiated_rate) amount from competing group by all having count(distinct negotiated_rate)=1 and count(*)=count(negotiated_rate))
 select distinct n,b,ein,provider_group_id,billing_code,amount from persons join ed using(provider_group_id) join clean using(n,billing_code)
 where tin_type='ein' and regexp_full_match(ein,'[0-9]{9}') and ein!='000000000' and b!='' and amount=negotiated_rate and service_codes='23' and mult=1 and setting='outpatient' and negotiation_arrangement='ffs' and expiration_date='12/31/9999' and negotiated_type='negotiated'""").fetchall()
    rawlinks = defaultdict(set)
    screen = defaultdict(set)
    for n, b, ein, g, c, d in rows:
        if (g, c, round(100 * d)) in terms and abs(100 * d - round(100 * d)) < 1e-7:
            screen[n, c].add((b, ein))
            rawlinks[n, c, b, ein].add((g, round(100 * d)))
    leads = set()
    matched = set()
    for (n, c), names in screen.items():
        if len(names) != 1:
            continue
        name, _ = next(iter(names))
        for z, city, address, f, ccn in loc[n]:
            leads.add((n, f, c))
            if {b for street, b in dac[n, z, city] if same(address, street)} == {name}:
                matched.add((n, f, c))
    summary = {
        "credit": 0,
        "source": SHA,
        "street_clinicians": len(loc),
        "term_keys": len(terms),
        "eligible_npi_joins": q("select count(distinct n) from persons").fetchone()[0],
        "leads": count(plans, leads),
        "prior_office_dac_matches": count(plans, matched),
        "holds": [
            "Projected DAC omits emergency specialty and previously unseen practitioners",
            "Emergency taxonomy, physical delivery, exact hospital participation and competing rates outside projection unresolved",
            "Year 9999 is a sentinel. Product scope only.",
        ],
    }

    return (summary, (plans, loc, screen, leads, rawlinks)) if details else summary


def count(plans, leads):
    units = {(p, f, c) for _, f, c in leads for p, areas in plans.items() if f in areas}
    return {
        "clinicians": len({n for n, _, _ in leads}),
        "counties": len({f for _, f, _ in leads}),
        "listings": len({(p, f) for p, f, _ in units}),
        "services": len(units),
    }


def emergency_practices(stream, targets):
    rows = csv.reader(stream)
    fields = [
        "NPI",
        "pri_spec",
        "Facility Name",
        "org_pac_id",
        "adr_ln_1",
        "adr_ln_2",
        "ln_2_sprs",
        "City/Town",
        "State",
        "ZIP Code",
        "adrs_id",
    ]
    header = next(rows)
    cols = [header.index(k) for k in fields]
    require(cols[0] == 0, "DAC schema")
    sites = defaultdict(set)
    for row in rows:
        if not row or row[0] not in targets:
            continue
        n, s, b, p, a, u, sup, c, state, z, site = (
            row[i].strip().upper() for i in cols
        )
        if state == "TX":
            sites[n, z[:5], c].add((a, u, sup, s, name(b), p, site))
    return sites


def eligible_site(records, address, business):
    hits = {r for r in records if same(address, r[0])}
    if len(hits) != 1:
        return None
    _, unit, suppress, specialty, company, pac, site = hits.pop()
    if (
        not unit
        and not suppress
        and specialty == "EMERGENCY MEDICINE"
        and company == business
        and pac
        and site
    ):
        return pac, site
    return None


def proof(plans, loc, screen, leads, rawlinks):
    targets = {n for n, _, _ in leads}
    with DAC.open("rb") as f:
        raw = Hashed(f)
        with io.TextIOWrapper(
            io.BufferedReader(raw, 512000), encoding="utf-8-sig", newline=""
        ) as stream:
            sites = emergency_practices(stream, targets)
        require(raw.sha.hexdigest() == DAC_SHA, "DAC drift")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "120MB", "max_temp_directory_size": "0GB"}
    ) as db:
        registry = db.execute(
            """select npi,city,postal,tax,county from read_parquet(?) where state='TX' and kind='1' and npi in (select unnest(?)) order by npi""",
            [str(REG / "registry.parquet"), sorted(targets)],
        ).fetchall()
    eligible = defaultdict(set)
    for n, city, z, tax, county in registry:
        if "207P00000X" in tax.split():
            eligible[n, z, city].add((tax, county))
    verified = []
    special = set()
    bills = set()
    for n, f, c in sorted(leads):
        ((b, ein),) = screen[n, c]
        for z, city, address, area, ccn in sorted(loc[n]):
            if area != f:
                continue
            key = n, z, city
            found = eligible_site(sites[key], address, b)
            tax = {t for t, county in eligible[key] if county in (None, f)}
            if tax:
                special.add((n, f, c))
            if found:
                bills.add((n, f, c))
            if not found or len(tax) != 1:
                continue
            verified.append(
                {
                    "npi": n,
                    "ccn": ccn,
                    "county": f,
                    "street": address,
                    "city": city,
                    "postal": z,
                    "code": c,
                    "business": b,
                    "pac": found[0],
                    "site": found[1],
                    "taxonomy": tax.pop(),
                    "plans": sorted(p for p, v in plans.items() if f in v),
                    "terms": sorted(rawlinks[n, c, b, ein]),
                }
            )
    return (
        {
            "emergency_taxonomy": count(plans, special),
            "emergency_billing": count(plans, bills),
            "both": count(
                plans, {(r["npi"], r["county"], r["code"]) for r in verified}
            ),
        },
        verified,
        hashlib.sha256(json.dumps(registry).encode()).hexdigest(),
    )


def save():
    summary, (plans, loc, screen, leads, rawlinks) = run(True)
    extra, records, registry = proof(plans, loc, screen, leads, rawlinks)
    summary.update(extra)
    summary["holds"] = [
        "Exact facility participation, service delivery, raw provider group and rate item fields remain unconfirmed",
        "Historical product projection only. Sentinel expiry.",
    ]
    print(json.dumps(summary, indent=2), flush=True)
    packed = json.dumps(
        {
            "summary": summary,
            "records": records,
            "dac": DAC_SHA,
            "registry_projection": registry,
            "inputs": {k: v[1] for k, v in FILES.items()},
        },
        sort_keys=True,
    ).encode()
    require(len(packed) < 2_000_000, "Review bound")
    with reservation(2_000_000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="tx29418-ed-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        (folder / "review.json").write_bytes(packed)
        print(folder.name, hashlib.sha256(packed).hexdigest(), len(packed), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--save"]:
        save()
    else:
        print(json.dumps(run(), indent=2))
