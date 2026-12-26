"""Withhold marketplace rates supported only by a group-market index."""

import hashlib
import json
from compression import zstd

from scripts.marketplace_oscar_ga_hold import isolated, signature
from scripts.national_verify import require
from scripts.wa_storage import ROOT

INDEX = "0daaaf96e3b01cd2fd2c90795378f07fca696d5489e685d4052a10bff12a7d45"
RATE = "8466d94484ae3fc5ea981568e6823207d085d177eb69d8863fe2c746d1619eaf"
ROSTER = "98f33f6440f715eb9a55029ddbeb319078fbce9e06b8e7ae1c1487e25a71e657"
NETWORK = "e271fe11a4e73f0fe2bb"


def group_only(structures, plans, url):
    matched = []
    for structure in structures:
        locations = {row["location"] for row in structure.get("in_network_files", [])}
        for plan in structure["reporting_plans"]:
            pid = plan["plan_id"]
            if pid[:14] not in plans:
                continue
            require(
                plan["plan_id_type"].lower() == "hios"
                and plan["plan_market_type"].lower() == "group",
                "Mixed or unresolved market",
            )
            if pid[14:] == "01":
                require(locations == {url}, "Different variant route")
                matched.append(pid[:14])
    require(set(matched) == plans, "Incomplete group attribution")
    return len(matched)


def hold_avmed(db):
    isolated(db)
    with zstd.open(ROOT / "archive/blobs/0d" / (INDEX + ".json.zst")) as f:
        raw = f.read(2000000)
    require(hashlib.sha256(raw).hexdigest() == INDEX, "AvMed index drift")
    data = json.loads(raw)
    rows = db.execute("""select plan,county,issuer,network,basis,services,negotiated,scoped,denominator from offering
         where state='FL' and issuer='19898' order by plan,county""").fetchall()
    require(signature(rows) == ROSTER, "AvMed baseline drift")
    plans = {row[0] for row in rows}
    evidence = set(
        db.execute("select plan,sha from evidence where plan like '19898FL%'")
    )
    require(evidence == {(p, RATE) for p in plans}, "Separate AvMed evidence")
    ((url,),) = db.execute("select url from source where sha=?", (RATE,)).fetchall()
    entries = group_only(data["reporting_structure"], plans, url)
    require(entries == 69 and len(plans) == 64 and len(rows) == 335, "AvMed scope")
    for name in (
        "verified_unit",
        "product_unit",
        "product_component",
        "hospital_unit",
        "clinician_unit",
        "official_supply",
    ):
        require(
            not db.execute(
                f"select 1 from {name} where plan like '19898FL%' limit 1"
            ).fetchone(),
            "Independent price source: " + name,
        )
    with db:
        db.execute(
            """create table if not exists market_conflict(network text primary key,source_sha text,index_sha text,snapshot text,reason text,entries integer)"""
        )
        db.execute(
            "insert or replace into market_conflict values(?,?,?,?,?,?)",
            (
                NETWORK,
                RATE,
                INDEX,
                data["last_updated_on"],
                "Group market only. Verify an individual market route.",
                entries,
            ),
        )
        db.execute("""insert into rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped)
        select state,plan,county,network,services,negotiated,scoped from offering where state='FL' and issuer='19898'""")
        db.execute(
            "update offering set services=0,negotiated=0,scoped=0 where state='FL' and issuer='19898'"
        )
    return len(rows), sum(r[5] > 0 for r in rows), sum(r[5] for r in rows)
