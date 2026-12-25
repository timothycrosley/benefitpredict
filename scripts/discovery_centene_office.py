"""Private independent billing leads at Ambetter preferred sites, no county assignment."""

import argparse
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path

import duckdb

from scripts.broad_roster import ROLES, wa
from scripts.discovery_centene_geography import (
    CONFIG,
    DEST,
    FOLDERS,
    REG,
    REGISTRY_SHA,
    norm,
)
from scripts.discovery_dac_subset import HASH, STREET
from scripts.discovery_ga import EVIDENCE, TIC, TIC_SHA
from scripts.discovery_rates import digest, require
from scripts.national_address import street_keys

DIR = Path("build/discovery-census")
DAC = "dfe475be8b91c111239e7038c0214a4f375a722168577b0586f8d741aec3beaa"


def registry(db):
    require(
        digest(DIR / "street.json") == STREET and digest(REG) == REGISTRY_SHA,
        "Source drift",
    )
    ids = sorted(
        {
            a["npi"]
            for a in json.loads((DIR / "street.json").read_bytes())["clinicians"]
            if a["registry_city_postal"]
        }
    )
    rows = db.execute(
        """select npi,state,postal,upper(trim(city)),tax from read_parquet(?)
    where kind='1' and county is null and npi in (from unnest(?)) order by all""",
        [str(REG), ids],
    ).fetchall()
    with (DIR / "centene_tax.json").open("x") as f:
        json.dump({"registry": REGISTRY_SHA, "rows": rows}, f, sort_keys=True)


TAX = "e10bf29c8bee37474127fa212cb8b31ddd601ae7c4ffe2b669d24a54315e1d36"
PINS = {
    "MS": "68b18276ba635ed13c0c421345d68e3bd6e2fcb6ffa5a85d261f6919ecfcb159",
    "MO": "80670322275162062ecfc346f66f4a6f2cf66f4bf28d460de3797e157555174d",
    "TN": "3ac58bf7a42ba21c3f72b3f989f746e42962f1985d7d5fda966ddc90085bbb4c",
    "KS": "a27cc02390dbb518016f87ff6332b77fec22b5265b3631cce17626694ecf1778",
    "IN": "af46a839df85952309422d12707cd01d9fc70354bff8825ab743e2361df0631b",
}
SPECIALTIES = {
    "FAMILY PRACTICE": "207Q0",
    "INTERNAL MEDICINE": "207R00000X",
    "GENERAL PRACTICE": "208D0",
    "NURSE PRACTITIONER": "363L",
    "PHYSICIAN ASSISTANT": "363A",
    "PEDIATRIC MEDICINE": "208000000X",
    "GENERAL SURGERY": "2086",
    "DIAGNOSTIC RADIOLOGY": "2085R0202X",
    "OBSTETRICS/GYNECOLOGY": "207V",
    "GASTROENTEROLOGY": "207RG0100X",
    "HEMATOLOGY/ONCOLOGY": "207RH",
    "PULMONARY DISEASE": "207RP1",
    "ORTHOPEDIC SURGERY": "207X",
    "UROLOGY": "2088",
    "NEUROLOGY": "2084N",
    "CLINICAL SOCIAL WORKER": "1041",
    "MENTAL HEALTH COUNSELOR": "101Y",
    "CARDIOVASCULAR DISEASE (CARDIOLOGY)": "207RC",
    "DERMATOLOGY": "207N",
    "PSYCHIATRY": "2084P08",
    "PHYSICAL THERAPY": "2251",
}


def suite(x):
    return norm(re.sub(r"^SUITE\b", "STE", (x or "").upper().strip()))


def office(a, rows):
    matches = [
        d
        for d in rows
        if all(a[k] == d[k] for k in ("npi", "state", "postal"))
        and norm(a["city"]) == norm(d["city"])
        and set(street_keys(a["street"])) & set(street_keys(d["street"]))
    ]
    if any(d["suppressed_suite"] for d in matches):
        return
    same = [d for d in matches if suite(d["suite"]) == suite(a["suite"])]
    if (
        not same
        or len(
            {
                (norm(d["business"]), d["pac"], d["address_id"], d["specialty"])
                for d in same
            }
        )
        != 1
    ):
        return
    d = same[0]
    if (
        norm(d["business"])
        and d["pac"]
        and d["address_id"]
        and d["specialty"] in SPECIALTIES
    ):
        return d


def candidates():
    for filename, pin in [
        ("street.json", STREET),
        ("centene_dac.json", DAC),
        ("centene_tax.json", TAX),
    ]:
        require(digest(DIR / filename) == pin, "Changed " + filename)
    dac = json.loads((DIR / "centene_dac.json").read_bytes())
    require(dac["sha256"] == HASH and dac["subset"] == "centene", "DAC source changed")
    by = defaultdict(list)
    for row in dac["rows"]:
        by[row["npi"]].append(row)
    taxes = defaultdict(set)
    for n, st, z, city, tax in json.loads((DIR / "centene_tax.json").read_bytes())[
        "rows"
    ]:
        taxes[n, st, z, city].add(tax)
    out = defaultdict(list)
    for i, a in enumerate(json.loads((DIR / "street.json").read_bytes())["clinicians"]):
        if not a["registry_city_postal"] or a["registry_county"] is not None:
            continue
        require(
            a["as_of"] == "2026-12-11"
            and a["year"] == 2027
            and a["tier"] == "PREFERRED",
            "Roster drift",
        )
        tax = taxes[a["npi"], a["state"], a["postal"], a["city"]]
        d = office(a, by[a["npi"]])
        if d and len(tax) == 1:
            out[a["state"]].append((i, a, d, next(iter(tax)).split()))
    return out


def products(st, issuer, index, url, catalog):
    names = Counter()
    for e in index["reporting_structure"]:
        if not e.get("in_network_files"):
            continue
        for p in e["reporting_plans"]:
            if p["plan_id"].startswith(issuer + st):
                require(
                    [f["location"] for f in e["in_network_files"]] == [url]
                    and p["plan_id_type"] == "hios"
                    and p["plan_market_type"] == "individual",
                    "Ambiguous product route",
                )
                names[p["plan_id"], p["plan_name"]] += 1
    result = {}
    for pid, title in catalog:
        require(
            pid.startswith(issuer + st)
            and pid not in result
            and names[pid[:10], "Ambetter " + st + " " + title] == 1,
            "Ambiguous title or product",
        )
        result[pid] = title
    return result


def source(db, st, index):
    issuer, folder, pin = FOLDERS[st]
    loc = DEST / folder
    require(digest(loc / "evidence.json") == pin, "State evidence changed")
    m = json.loads((loc / "evidence.json").read_bytes())
    require(
        m["index"] == TIC_SHA
        and m["registry"] == REGISTRY_SHA
        and m["directory_hash"] == EVIDENCE
        and m["state"] == st,
        "Scope changed",
    )
    cat = loc / "catalog.parquet"
    require(digest(cat) == m["files"][cat.name], "Catalog drift")
    plans = products(
        st,
        issuer,
        index,
        m["url"],
        db.execute(
            "select distinct plan_id,name from read_parquet(?) where network=? order by 1",
            [str(cat), m["network"]],
        ).fetchall(),
    )
    p = Path(m["source"])
    require(digest(p / "evidence.json") == PINS[st], "Loader changed")
    meta = json.loads((p / "evidence.json").read_bytes())
    require(
        meta["inputs"]["digest"] == m["sha256"]
        and meta["inputs"]["date"] == m["inputs"][1]
        and all(digest(p / k) == v for k, v in meta["hashes"].items()),
        "Typed data drift",
    )
    return p, {
        "plans": plans,
        "network": m["network"],
        "folder": str(loc),
        "evidence": pin,
        "source": str(p),
        "typed": PINS[st],
        "disclosure": m["url"],
        "sha256": m["sha256"],
        "filename_date": m["inputs"][0],
        "last_updated_on": m["inputs"][1],
    }


def selected(db, p, label, ids):
    groups = {
        int(k): v
        for k, v in json.loads((p / "groups.json").read_bytes()).items()
        if label in v
    }
    db.execute(
        """create or replace temp table scoped as select distinct provider_group_id,npi,tin,tin_type,trim(business_name) business_name
      from read_parquet(?) where provider_group_id in (from unnest(?)) and npi in (from unnest(?))""",
        [str(p / "providers.parquet"), list(groups), ids],
    )
    rates = db.execute(
        """with raw as (select *, count(*) over(partition by rate_group_id) multiplicity from read_parquet(?))
          select distinct scoped.*,raw.* from scoped join read_parquet(?) using(provider_group_id)
          join raw using(rate_group_id) where billing_code_type='CPT' and billing_class='professional'
          and (service_codes is null or service_codes='' or list_has_any(string_split(service_codes,','), ['11','22']))
          and coalesce(modifiers,'')='' order by all""",
        [str(p / "rates.parquet"), str(p / "rate_providers.parquet")],
    )
    cols = [f[0] for f in rates.description]
    rows = [dict(zip(cols, r)) for r in rates.fetchall()]
    for row in rows:
        row["labels"] = groups[row["provider_group_id"]]
    return rows


def eligible(t, pos):
    return (
        t["service_codes"] == pos
        and t["multiplicity"] == 1
        and t["negotiated_type"] == "negotiated"
        and t["setting"] == "outpatient"
        and t["negotiation_arrangement"] == "ffs"
        and t["expiration_date"] == "12/31/9999"
        and t["modifiers"] == ""
        and t["tin_type"] == "ein"
        and re.fullmatch(r"[0-9]{2}-?[0-9]{7}", t["tin"] or "")
        and norm(t["business_name"])
        and t["negotiated_rate"] >= 0.2
        and abs(t["negotiated_rate"] * 100 - round(t["negotiated_rate"] * 100)) < 1e-7
    )


def isolated(rows):
    people = defaultdict(set)
    bills = defaultdict(set)
    for t in rows:
        for pos in ("11", "22"):
            if t["service_codes"] and pos not in t["service_codes"].split(","):
                continue
            k = (t["billing_code"], pos)
            signature = (
                norm(t["tin"]),
                norm(t["business_name"]),
                t["rate_group_id"],
                t["provider_group_id"],
            )
            people[t["npi"], k].add(signature)
            bills[norm(t["tin"]), k].add(signature)
    for t in rows:
        pos = t["service_codes"]
        k = t["billing_code"], pos
        if (
            pos in ("11", "22")
            and eligible(t, pos)
            and len(people[t["npi"], k]) == len(bills[norm(t["tin"]), k]) == 1
        ):
            yield t


def roles(t, tax, specialty):
    for role, mod, places in wa.rules("CPT", t["billing_code"]):
        if (
            not mod
            and t["service_codes"] in places
            and any(
                code.startswith(ROLES[role]) and code.startswith(SPECIALTIES[specialty])
                for code in tax
            )
        ):
            yield role


def build(db):
    path = DEST.parents[1] / "archive/blobs/e8" / (TIC_SHA + ".json.zst")
    with zstd.open(path, "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == TIC_SHA, "Changed raw index")
    index = json.loads(raw)
    states = {}
    for st, sites in sorted(candidates().items()):
        p, meta = source(db, st, index)
        label = "Exchange " + ("KA" if st == "KS" else st)
        rows = selected(db, p, label, sorted({a["npi"] for _, a, _, _ in sites}))
        ids = {k: i for i, k in enumerate(sorted({norm(t["tin"]) for t in rows}), 1)}
        links = []
        terms = defaultdict(list)
        for t in isolated(rows):
            terms[t["npi"]].append(t)
        for i, a, d, tax in sites:
            require(set(a["plans"]) <= set(meta["plans"]), "Unexpected plan")
            for t in terms[a["npi"]]:
                if norm(t["business_name"]) != norm(d["business"]):
                    continue
                for role in roles(t, tax, d["specialty"]):
                    term = {k: v for k, v in t.items() if k != "tin"}
                    term["billing_key"] = ids[norm(t["tin"])]
                    links.append(
                        {
                            "street_index": i,
                            "site": {
                                k: v
                                for k, v in a.items()
                                if k not in ("ccn", "county", "cms_street")
                            },
                            "dac": d,
                            "term": term,
                            "role": role,
                            "tax": tax,
                        }
                    )
        states[st] = {
            **meta,
            "matched_sites": len(sites),
            "label": label,
            "links": links,
        }
        print(
            st,
            len(sites),
            len(rows),
            len(links),
            len({x["term"]["npi"] for x in links}),
            Counter((x["role"], x["term"]["service_codes"]) for x in links),
        )
    return {
        "checked": "2026-12-25",
        "states": states,
        "index": TIC,
        "index_sha256": TIC_SHA,
        "street": STREET,
        "dac": DAC,
        "registry": REGISTRY_SHA,
        "subset": TAX,
        "scope": "Private billing leads. No county, POS at this address, product-to-plan attribution, or current rate established. File-local billing keys only.",
    }


FIRST = "b674b6918e83b57b3ccc2a90f601f1e557be38807e2038fe2b5f022a3c6f9890"
OSCAR = "6637de9a2db9a7aace87565222c216e05fd820dfb63ed63d42f81d496f846a5c"


def audit(db):
    first = DIR / "centene_office.json"
    oscar = DIR.parent / "discovery-oscar/dac.json"
    require(
        digest(first) == FIRST and digest(oscar) == OSCAR, "Changed candidate files"
    )
    pilot = {
        (a["site"]["state"], a["site"]["postal"])
        for a in json.loads(oscar.read_bytes())["links"]
        if a["primary_confirmed"]
    }
    doc = json.loads(first.read_bytes())
    doc.update(first=FIRST, oscar=OSCAR)
    for st, meta in doc["states"].items():
        p = Path(meta["source"])
        require(
            digest(p / "evidence.json") == PINS[st]
            and all(
                digest(p / k) == v
                for k, v in json.loads((p / "evidence.json").read_bytes())[
                    "hashes"
                ].items()
            ),
            "Changed terms",
        )
        groups = [
            int(k)
            for k, v in json.loads((p / "groups.json").read_bytes()).items()
            if meta["label"] in v
        ]
        npis = sorted({a["term"]["npi"] for a in meta["links"]})
        # Keep one row per distinct biller and provider group, independent of NPI.
        # The target NPI subset supplies the EIN for each pending lead.
        db.execute(
            """create or replace temp table all_bills as select distinct provider_group_id,
        replace(tin,'-','') bill, tin_type, trim(business_name) business,
        case when npi in (from unnest(?)) then npi end person
        from read_parquet(?) where provider_group_id in (from unnest(?))""",
            [npis, str(p / "providers.parquet"), groups],
        )
        target = defaultdict(set)
        for group, npi, bill in db.execute(
            "select provider_group_id,person,bill from all_bills where person is not null"
        ).fetchall():
            target[group, npi].add(bill)
        seen = defaultdict(set)
        for bill, typ, bn, c, g, r in db.execute(
            """with relevant as (
          select distinct bill,tin_type,business,provider_group_id from all_bills
          where bill in (select bill from all_bills where person is not null))
          select distinct bill,tin_type,business,billing_code,provider_group_id,rate_group_id from relevant
          join read_parquet(?) as assoc using(provider_group_id) join read_parquet(?) as prices using(rate_group_id)
          where billing_code_type='CPT' and billing_class='professional' and coalesce(modifiers,'')=''
          and (coalesce(service_codes,'')='' or list_contains(string_split(service_codes,','),'11'))""",
            [str(p / "rate_providers.parquet"), str(p / "rates.parquet")],
        ).fetchall():
            seen[bill, c].add((typ, norm(bn), g, r))
        accepted = []
        held = []
        for a in meta["links"]:
            t = a["term"]
            require(t["service_codes"] == "11", "Reconsider POS")
            g = t["provider_group_id"]
            bills = target[g, t["npi"]]
            good = len(bills) == 1 and seen[next(iter(bills)), t["billing_code"]] == {
                ("ein", norm(t["business_name"]), g, t["rate_group_id"])
            }
            a["oscar_pilot_zip"] = (st, a["site"]["postal"]) in pilot
            a["narrow_primary"] = a["role"] == "primary" and t["billing_code"] in {
                "99202",
                "99395",
                "99396",
                "99397",
            }
            (accepted if good else held).append(a)
        meta["links"] = accepted
        meta["held_biller_conflict"] = held
        print(
            st,
            len(accepted),
            len(held),
            sum(a["narrow_primary"] for a in accepted),
            sum(a["site"]["accepting"] == "accepting" for a in accepted),
        )
    return doc


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-registry", action="store_true")
    parser.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    with duckdb.connect(config=CONFIG) as db:
        if args.project_registry:
            registry(db)
        else:
            result = audit(db) if args.audit else build(db)
            path = DIR / ("centene_audit.json" if args.audit else "centene_office.json")
            with path.open("x") as f:
                json.dump(result, f, sort_keys=True)
            print(digest(path))
