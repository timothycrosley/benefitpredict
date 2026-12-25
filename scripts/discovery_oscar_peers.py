"""Private Ohio Oscar peer check. Emit aggregates only, without clinician details."""

import json
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.discovery_centene_geography import CONFIG, DEST
from scripts.discovery_oscar import DIR
from scripts.discovery_rates import digest, require

BASE = DEST / "oscar-oh-5iw1mumz"
PINS = {
    "OH020": "1502a01a22d6a58bc342641bc0875e18dd3b00515c38157d41a73d962f655643",
    "OH007": "eea1bd25b0b404fd372e19d74bcd5e01710071c6e0525f41ebfc355c856f0be3",
}
TYPED = {
    "OH020": "eb8b60a6d57dd39c212103a6d690b7275645e183ede484ff82e9e8dc41b5c8a3",
    "OH007": "14d95c5a1038e60fcd6de701b4fe47e9f32a6f92fda9ad9dcbbc62c9229230ba",
}
LINKS = "6637de9a2db9a7aace87565222c216e05fd820dfb63ed63d42f81d496f846a5c"


def split_pair(places):
    if len(places) != 2:
        return False
    a, b = (set((p or "").split(",")) for p in places)
    return (
        not a & b
        and "11" in a | b
        and all(len(x) == 2 and x.isdecimal() for x in a | b)
    )


def audit(db):
    path = DIR / "dac.json"
    require(digest(path) == LINKS, "Link drift")
    links = [
        r["term"]
        for r in json.loads(path.read_bytes())["links"]
        if r["primary_confirmed"]
        and r["site"]["postal"] == "43344"
        and r["site"]["accepting"] == "accepting"
    ]
    people = sorted({a["npi"] for a in links})
    codes = sorted({a["code"] for a in links})
    require(
        len(people) == 2 and len(links) == 6 and codes == ["99203", "99213", "99395"],
        "Cohort",
    )
    for key, pin in PINS.items():
        meta = BASE / f"{key}-evidence.json"
        require(digest(meta) == pin, "Disclosure changed")
        h = json.loads(meta.read_bytes())
        src = Path(h["source"])
        require(digest(src / "evidence.json") == TYPED[key], "Typed manifest drift")
        doc = json.loads((src / "evidence.json").read_bytes())
        require(
            doc["inputs"]["digest"] == h["sha256"]
            and all(digest(src / k) == v for k, v in doc["hashes"].items()),
            "Typed file changed",
        )
        db.execute(
            """create or replace temp table pay as select *,replace(tin,'-','') bill,
        npi in (from unnest(?)) hit from read_parquet(?)""",
            [people, str(src / "providers.parquet")],
        )
        if key == "OH020":
            db.execute(
                "create temp table target as select distinct bill from pay where hit"
            )
            require(
                db.execute("select count(*) from target").fetchone() == (1,),
                "Multiple target EINs",
            )
        db.execute(
            "create or replace temp table peers as select * from pay where hit or bill in (from target)"
        )
        if key == "OH007":
            require(
                db.execute("select count(*) from peers").fetchone() == (0,),
                "Check alternate product",
            )
            continue
        require(
            db.execute("""select count(distinct npi),count(distinct business_name),count(distinct provider_group_id) filter(where hit),
        count(*) filter(where tin_type is distinct from 'ein' or business_name is null) from peers""").fetchone()
            == (139, 1, 28, 0),
            "Check billing identities",
        )
        db.execute(
            """create temp table terms as select * from peers join read_parquet(?) as rp using(provider_group_id)
        join read_parquet(?) as rr using(rate_group_id) where billing_code in (from unnest(?))""",
            [str(src / "rate_providers.parquet"), str(src / "rates.parquet"), codes],
        )
    return validate_terms(db, links, people, codes)


def validate_terms(db, links, people, codes):
    result = {}
    for code in codes:
        group = db.execute(
            """select distinct provider_group_id,rate_group_id,business_name,negotiated_rate,expiration_date,
        service_codes,setting,billing_class,billing_code_type,modifiers,negotiated_type,negotiation_arrangement from terms where billing_code=?""",
            [code],
        ).fetchall()
        require(
            split_pair([r[5] for r in group])
            and len({r[:3] for r in group}) == 1
            and len({r[3] for r in group}) == 2,
            "Competing prices",
        )
        (office,) = [r for r in group if "11" in r[5].split(",")]
        require(
            office[6:] == ("both", "professional", "HCPCS", "", "negotiated", "ffs"),
            "Changed office scope",
        )
        members = db.execute(
            """select npi,count(*),count(distinct service_codes) from terms where billing_code=? group by npi""",
            [code],
        ).fetchall()
        require(
            set(people) <= {r[0] for r in members}
            and all(r[1:] == (2, 2) for r in members),
            "Incomplete scope",
        )
        for t in links:
            if t["code"] == code:
                require(
                    (
                        t["group_id"],
                        t["business"],
                        int(t["cents"]),
                        t["expires"],
                        t["places"],
                        t["setting"],
                    )
                    == (
                        str(office[0]),
                        office[2],
                        Decimal(str(office[3])) * 100,
                        *office[4:7],
                    ),
                    "Term mismatch",
                )
        result[code] = len(members) - len(people)
    return result


if __name__ == "__main__":
    with duckdb.connect(config=CONFIG) as db:
        print(audit(db))
