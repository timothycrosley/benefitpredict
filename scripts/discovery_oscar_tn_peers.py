"""Oscar TN033, independent office peer review. Report only anonymous counts."""

import json
from pathlib import Path

import duckdb

from scripts.discovery_centene_geography import CONFIG, DEST
from scripts.discovery_oscar import DIR
from scripts.discovery_oscar_peers import LINKS, validate_terms
from scripts.discovery_rates import digest, require

RANGE = "e767f5fd5ff0a5ab52d03aad6ca9b3792114966db462d548dd625c4f8c458649"
PANEL = "c2d8517bb6033bf2800c9cfbf87cc7b1cee5b55072560719dc3ae783ac98679a"
TYPED = "9fd526072360c31f9f042de48f43230a6c5d7c7d54d4ca74cae4775ba3e3709c"
# Each cohort is one expected biller. The last is an RHC exclusion check.
COHORTS = (
    ("47189", (1, 2), 11, 3),
    ("47189", (0,), 6, 3),
    ("47119", (6,), 3, 2),
    ("47119", (7,), 3, 3),
)


def complete(links, expected, codes):
    persons = {l["npi"] for l in links}
    return (
        len(persons) == expected
        and len(links) == expected * len(codes)
        and {(l["npi"], l["code"]) for l in links}
        == {(p, c) for p in persons for c in codes}
    )


def audit(db):
    path = DIR / "dac.json"
    geo = DIR.parent / "discovery-census/oscar-range.json"
    panel = DEST / "oscar-tn-lxmt85q9/TN033-evidence.json"
    require(
        digest(path) == LINKS and digest(geo) == RANGE and digest(panel) == PANEL,
        "Source drift",
    )
    all_links = json.loads(path.read_bytes())["links"]
    ranges = json.loads(geo.read_bytes())
    info = json.loads(panel.read_bytes())
    src = Path(info["source"])
    require(digest(src / "evidence.json") == TYPED, "Typed manifest changed")
    meta = json.loads((src / "evidence.json").read_bytes())
    require(
        meta["inputs"]["network"] == "Individual Tennessee"
        and info["products"] == ["23552TN002"]
        and meta["inputs"]["digest"] == info["sha256"]
        and all(digest(src / k) == v for k, v in meta["hashes"].items()),
        "Typed inputs changed",
    )
    db.execute(
        "create temp table pay as select *,replace(tin,'-','') bill from read_parquet(?)",
        [str(src / "providers.parquet")],
    )
    result = []
    bills = set()
    seen = set()
    for county, addresses, count, n in COHORTS:
        codes = ["99203", "99213", "99395"][:n]
        links = []
        for x in ranges["results"]:
            if x["address"] not in addresses or not x["review"]:
                continue
            g = ranges["geo"][x["address"]]
            row = all_links[x["link"]]
            require(
                g["county"] == county
                and g["face"]
                and not g["uncertain"]
                and x["suite_consistent"]
                and row["primary_confirmed"]
                and row["site"]["accepting"] == "accepting"
                and len(x["review"]) == 3,
                "Address or role change",
            )
            links.append(row["term"])
        require(complete(links, count, codes), "Cohort incomplete")
        people = sorted({t["npi"] for t in links})
        require(not seen.intersection(people), "Repeated person")
        seen.update(people)
        ((bill,),) = db.execute(
            "select distinct bill from pay where npi in (from unnest(?))", [people]
        ).fetchall()
        require(bill and bill not in bills, "Repeated or absent billing identity")
        bills.add(bill)
        require(
            db.execute(
                "select count(distinct business_name),count(*) filter(where tin_type is distinct from 'ein' or business_name is null) from pay where bill=?",
                [bill],
            ).fetchone()
            == (1, 0),
            "Conflicting entity",
        )
        db.execute(
            """create or replace temp table terms as select * from pay join read_parquet(?) rp using(provider_group_id)
        join read_parquet(?) rr using(rate_group_id) where bill=? and billing_code in (from unnest(?))""",
            [
                str(src / "rate_providers.parquet"),
                str(src / "rates.parquet"),
                bill,
                codes,
            ],
        )
        result.append(
            (county, addresses, len(links), validate_terms(db, links, people, codes))
        )
    return result


if __name__ == "__main__":
    with duckdb.connect(config=CONFIG) as db:
        print(audit(db))
