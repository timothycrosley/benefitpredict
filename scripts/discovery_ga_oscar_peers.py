"""Replay selected secondary Oscar GA office leads, including all typed billing peers."""

import gzip
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.discovery_ga_office import (
    DAC_SHA,
    OUT,
    PINS,
    REPORT,
    TAGS,
    match,
    norm,
    read,
    suite,
    zipareas,
)
from scripts.discovery_rates import digest, require

REVIEW = Path("build/discovery-ga-oscar/review.json")
TYPED = {
    "065": "2ba08eb9cc0077215a4bae5494373fa5a833ce46a137ebf36bad95e306c2ba46",
    "063": "b115dbb2650cf9fc84880390b1974fd3e2de9db03cdefd338202af89dd8d386e",
}
TARGETS = {
    ("31324", "GASTROENTEROLOGY"): ("Gastroenterologist", 4, "99204 99214"),
    ("31029", "DERMATOLOGY"): (
        "Dermatologist",
        1,
        "10060 11102 11104 11200 11402 17000 17110 99204 99214",
    ),
    ("31029", "PHYSICIAN ASSISTANT"): (
        "Physician Assistant",
        1,
        "99202 99203 99205 99212 99213 99215 99391 99392 99393 99394 99395 99396 99397 99401",
    ),
}


def unit(row):
    r = dict(row)
    m = re.fullmatch(r"(.+?)\s+(?:STE|SUITE)\.?\s+([A-Z0-9-]+)", r["street"].upper())
    if m and not r["suite"]:
        r.update(street=m[1], suite="STE " + m[2])
    r["suite"] = re.sub(
        r"^(STE|SUITE)\.?\s+(?=[A-Z0-9])", "STE ", r["suite"].strip().upper()
    )
    return r


def org(s):
    return norm(s.replace("&", " AND "))


def pinned(directory, pin):
    file = directory / "evidence.json"
    require(digest(file) == pin, "Changed evidence")
    data = json.loads(file.read_bytes())
    for name, h in data.get("hashes", data.get("exports", {})).items():
        require(digest(directory / name) == h, "Changed " + name)
    return data


def load(db, tag):
    (panel,) = [REPORT / k for k in PINS if "GA" + tag in k]
    (compact,) = [REPORT / k for k in TAGS if "GA" + tag in k]
    m = pinned(panel, PINS[panel.name])
    proof = pinned(compact, TAGS[compact.name])
    root = Path(m["source"])
    typed = pinned(root, TYPED[tag])
    require(
        typed["inputs"]["digest"] == m["sha256"] and proof["projection"] == str(panel),
        "Panel mismatch",
    )
    db.execute(
        f"""create temp table roster{tag} as
 select npi,zip5 postal,locality city,street,suite,accepting,specialty,state,registry_match,city regcity,postal regpostal,plan_ids
 from read_parquet(?) where kind='1' and state='GA' and as_of='2026-12-19'""",
        [[str(panel / f) for f in m["exports"]]],
    )
    return root, compact / "proof.parquet"


def candidates(db, dac, plans, proof, postal, role):
    label, num, codes = TARGETS[postal, role]
    people = set()
    aligned = set()
    groups = set()
    for s in read(
        db, f"select * from roster065 where postal='{postal}' and accepting='accepting'"
    ):
        if label not in json.loads(s["specialty"]):
            continue
        n = s["npi"]
        site = unit(s)
        rows = [unit(r) for r in dac[n]]
        peers = [
            unit(r)
            for r in read(
                db, f"select * from roster065 where npi='{n}' and postal='{postal}'"
            )
        ]
        if not suite(site, rows) or not suite(site, peers):
            continue
        valid = [b for b in rows if match(site, b)]
        if len({(org(b["business"]), b["pac"], b["address_id"]) for b in valid}) != 1:
            continue
        b = valid[0]
        if b["specialty"] != role or not b["address_id"] or not b["pac"]:
            continue
        terms = db.execute(
            """select distinct ein,business_name,code from read_parquet(?) where npi=? and consistent and code in (from unnest(?)) and modifiers='' and setting='both' and billing_class='professional' and negotiated_type='negotiated' and negotiation_arrangement='ffs' and list_contains(string_split(service_codes,','),'11') and expires>date '2027-01-01' and cents>0""",
            [str(proof), n, codes.split()],
        ).fetchall()
        if {c for _, _, c in terms} != set(codes.split()):
            continue
        if not all(org(bus) == org(b["business"]) for _, bus, _ in terms):
            continue
        require(set(s["plan_ids"].split(",")) == plans, "Plan membership")
        if postal == "31324":
            require(
                not s["suite"]
                and bool(site["suite"])
                and norm(terms[0][1]) == norm(b["business"]),
                "Suite or group mismatch",
            )
        for ein, bus, _ in terms:
            groups.add((b["pac"], b["address_id"], ein, bus))
        people.add(n)
        if (
            s["registry_match"] == "missing"
            and s["regpostal"] == postal
            and norm(s["city"]) == norm(s["regcity"])
        ):
            aligned.add(n)
    require(len(people) == num and len(groups) == 1, "Target cohort")
    return sorted(people), len(aligned), next(iter(groups))[2:]


def audit(db, tag, root, people, billing, postal, codes):
    ein, business = billing
    roster = db.execute(
        f"select count(distinct npi) from roster{tag} where postal=? and npi in (from unnest(?))",
        [postal, people],
    ).fetchone()[0]
    listed = db.execute(
        f"select distinct plan_ids from roster{tag} where postal=? and npi in (from unnest(?))",
        [postal, people],
    ).fetchall()
    actual = sorted({p for (r,) in listed for p in r.split(",")})
    expected = sorted(
        p
        for p, r in json.loads(REVIEW.read_bytes())["plans"].items()
        if r["network_tag"] == tag
    )
    require(
        actual == ([] if tag == "063" and postal == "31324" else expected)
        and len(listed) <= 1,
        "Directory overlap changed",
    )
    db.execute(
        """create or replace temp table pay as select *,replace(tin,'-','') bill,npi in (from unnest(?)) hit from read_parquet(?)""",
        [people, str(root / "providers.parquet")],
    )
    db.execute(
        """create or replace temp table peers as select *,bill=? and business_name=? selected from pay where bill in (select bill from pay where hit) or hit""",
        [ein, business],
    )
    require(
        db.execute(
            "select count(*) from peers where tin_type is distinct from 'ein' or nullif(bill,'') is null or business_name is null"
        ).fetchone()
        == (0,),
        "Review billing",
    )
    db.execute(
        """create or replace temp table terms as select * from peers join read_parquet(?) as rp using(provider_group_id) join read_parquet(?) as rr using(rate_group_id) where billing_code in (from unnest(?)) and list_contains(string_split(service_codes,','),'11')""",
        [
            str(root / "rate_providers.parquet"),
            str(root / "rates.parquet"),
            codes.split(),
        ],
    )
    require(
        db.execute(
            """select count(*) from terms where (setting,billing_class,billing_code_type,modifiers,negotiated_type,negotiation_arrangement) is distinct from ('both','professional','HCPCS','','negotiated','ffs') or expiration_date is null or expiration_date not in ('2028-01-01','9999-12-31')"""
        ).fetchone()
        == (0,),
        "Check terms",
    )
    return {
        "directory_npis_in_zip": roster,
        "directory_plans_in_zip": actual,
        "office_terms": read(
            db,
            """select billing_code,expiration_date,selected as compact_group,count(distinct bill) bills,count(distinct provider_group_id) provider_groups,count(distinct npi) members,count(distinct npi) filter(where hit) matched,count(distinct negotiated_rate) amounts,count(distinct negotiated_rate) filter(where hit) hit_amounts from terms group by all order by 1,2,3""",
        ),
    }


def run():
    require(
        digest(OUT) == DAC_SHA
        and digest(REVIEW)
        == "d00fb974d638e52cfd687ce376ec8abee8247e1ce4f61b0f07042d38e39a242f",
        "Inputs changed",
    )
    doc = json.loads(REVIEW.read_bytes())
    plans = {p for p, r in doc["plans"].items() if r["network_tag"] == "065"}
    dac = defaultdict(list)
    for b in json.loads(gzip.decompress(OUT.read_bytes()))["rows"]["oscar"]:
        dac[b["npi"]].append(b)
    z = zipareas()
    result = []
    with (
        duckdb.connect(
            config={"threads": 1, "memory_limit": "135MB", "temp_directory": ""}
        ) as db,
        sqlite3.connect(
            f"file:{REPORT}/inventory.sqlite?mode=ro&immutable=1", uri=True
        ) as con,
    ):
        src = {tag: load(db, tag) for tag in TYPED}
        for (postal, role), (_, _, codes) in TARGETS.items():
            people, aligned, billing = candidates(
                db, dac, plans, src["065"][1], postal, role
            )
            require(
                len(plans) == 24
                and all(
                    doc["routes"]["065"]["counties"].get(c) == []
                    and c not in doc["routes"]["063"]["counties"]
                    for c in z[postal]
                ),
                "Check area",
            )
            gaps = {
                c: sorted(
                    plans.intersection(
                        p
                        for (p,) in con.execute(
                            "select plan from current_basket where county=? and issuer='58081' and current_services=0",
                            (c,),
                        )
                    )
                )
                for c in sorted(z[postal])
            }
            result.append(
                {
                    "postal": postal,
                    "dac_role": role,
                    "registry_city_zip_only": aligned,
                    "secondary": len(people) - aligned,
                    "065_full_counties_gap_plans": gaps,
                    "065_directory_plans": sorted(plans),
                    "panels": {
                        tag: audit(db, tag, src[tag][0], people, billing, postal, codes)
                        for tag in TYPED
                    },
                }
            )
    return {
        "scope": "Hold all. Split ZIP, competing schedules or unverified service scope. No site assignment.",
        "typed": TYPED,
        "review": result,
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
