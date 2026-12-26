"""Audit dated GA Oscar billing for empty counties, with separate secondary sites."""

import gzip
import json
import os
import sqlite3
from collections import Counter, defaultdict

import duckdb

from scripts.discovery_ga_dac import OUT, PINS, REPORT
from scripts.discovery_oscar_dac import PRIMARY, match, norm
from scripts.discovery_tiger import digest, require, suite, zipareas

TAGS = {
    "oscar-GA063-terms-oklyhfdj": "3f0a66f22fbf0cdc8c01cb65837162567649a4937a6ad96c2eef3b9a598ccda9",
    "oscar-GA065-terms-ok_u7f55": "a14631ef7e5459ec87054f670fde8757803f612736d9613585eb23e60c0239c5",
}
DAC_SHA = "b2bbb634f666da4aaa6be33c43eb815ac6b6dc8a52610d731edd72c3a28df11f"


def read(db, sql):
    cur = db.execute(sql)
    cols = [x[0] for x in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def scan(db, tag, dac, gaps, z):
    d = REPORT / tag
    p = d / "proof.parquet"
    require(digest(d / "evidence.json") == TAGS[tag], "Rate evidence drift")
    m = json.loads((d / "evidence.json").read_bytes())
    src = REPORT / m["projection"].split("/")[-1]
    require(
        digest(p) == m["exports"][p.name]
        and digest(src / "evidence.json") == PINS[src.name],
        "Panel drift",
    )
    e = json.loads((src / "evidence.json").read_bytes())
    prices = defaultdict(list)
    for r in read(
        db,
        f"""with fullpanel as (select *,count(*) over(partition by npi, code) n,
 count(distinct (cents,service_codes,setting,expires)) over(partition by ein,code) terms
 from '{p}') select * exclude(ein,n,terms) from fullpanel where consistent and n=1 and terms=1 and role='primary' and code in ('99202','99203','99204','99212','99213','99214','99215','99395','99396','99397') and billing_class='professional' and modifiers='' and negotiation_arrangement='ffs' and negotiated_type='negotiated' and setting='both' and list_contains(string_split(service_codes,','),'11') and expires>date '2027-01-01' and cents>0 order by npi,code""",
    ):
        r["expires"] = str(r["expires"])
        prices[r["npi"]].append(r)
    sites = defaultdict(list)
    for st in ("missing", "other_site"):
        f = src / (st + ".parquet")
        require(digest(f) == e["exports"][f.name], "Roster drift")
        for x in read(
            db,
            f"""select npi,as_of,plan_ids,zip5 as postal,locality as city,street,suite,accepting,specialty,state,registry_match,city as regcity,postal as regpostal from '{f}' where kind='1' and state='GA' and as_of='2026-12-19' order by npi,zip5,street,suite,plan_ids""",
        ):
            if x["npi"] in prices:
                sites[x["npi"]].append(x)
    for n, locations in sites.items():
        for s in locations:
            if (
                s["accepting"] != "accepting"
                or not suite(s, locations)
                or not suite(s, dac[n])
            ):
                continue
            valid = [b for b in dac[n] if match(s, b)]
            if (
                len({(norm(b["business"]), b["pac"], b["address_id"]) for b in valid})
                != 1
            ):
                continue
            b = valid[0]
            if (
                not b["pac"]
                or not b["address_id"]
                or not any(
                    PRIMARY.get(t) == b["specialty"] for t in json.loads(s["specialty"])
                )
            ):
                continue
            plans = s["plan_ids"].split(",")
            possible = {
                c: sorted(gaps[c].intersection(plans))
                for c in sorted(z[s["postal"]])
                if gaps[c].intersection(plans)
            }
            if not possible:
                continue
            aligned = (
                s["registry_match"] == "missing"
                and s["regpostal"] == s["postal"]
                and norm(s["regcity"] or "") == norm(s["city"])
            )
            for term in prices[n]:
                if norm(term["business_name"]) == norm(b["business"]):
                    yield {
                        "site": s,
                        "dac_row": b["row"],
                        "primary_site": aligned,
                        "term": term,
                        "possible": possible,
                        "counties": sorted(z[s["postal"]]),
                    }


def run():
    require(digest(OUT) == DAC_SHA, "Changed subset")
    dac = defaultdict(list)
    for b in json.loads(gzip.decompress(OUT.read_bytes()))["rows"]["oscar"]:
        dac[b["npi"]].append(b)
    gaps = defaultdict(set)
    with sqlite3.connect(
        f"file:{REPORT}/inventory.sqlite?immutable=1&mode=ro", uri=True
    ) as con:
        for plan, c in con.execute(
            "select plan,county from current_basket where issuer='58081' and current_services=0"
        ):
            gaps[c].add(plan)
    z = zipareas()
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "175MB", "temp_directory": ""}
    ) as db:
        return {k: list(scan(db, k, dac, gaps, z)) for k in TAGS}


if __name__ == "__main__":
    os.umask(0o077)
    links = run()
    for k, v in links.items():
        print(
            k,
            len(v),
            Counter(r["site"]["postal"] for r in v if r["primary_site"]).most_common(
                15
            ),
        )
    p = OUT.with_name("ga-office.json.gz")
    with p.open("xb") as f:
        f.write(
            gzip.compress(
                json.dumps(
                    {
                        "checked": "2026-12-25",
                        "scope": "Prior product only, held for geography, tier and current confirmation",
                        "terms": TAGS,
                        "sites": PINS,
                        "dac": DAC_SHA,
                        "links": links,
                    },
                    sort_keys=True,
                ).encode(),
                mtime=0,
            )
        )
    print(digest(p))
