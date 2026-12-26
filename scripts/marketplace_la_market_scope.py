"""Hold four HMOLA group-labeled IDs only. Keep mixed schedule peers intact."""

import hashlib
import json
from compression import zstd

from scripts.marketplace_oscar_ga_hold import isolated, signature
from scripts.national_verify import require
from scripts.wa_storage import ROOT

INDEX = "05cb0817f3fa4c66c72bf9b16821ee9ee539f2f46d6d50a7354cfa1740db1a49"
INDEX_URL = "https://bcbsla.sapphiremrfhub.com/tocs/202612/2026-12-01_hmola_index.json"
ROSTER = "ebe3651cfc661375b721ef8176f1728d5f2cca7ebce65ed290bae98790777383"
TARGETS = {
    "19636LA0220020": (
        "H008",
        "1edbdde3a379d2465aa0b3d655ca2aaf66818251e4b3b175ca8136466d6a80df",
    ),
    "19636LA0230012": (
        "H009",
        "f66da94081ab66a35d9d8bb5bdbefaccd7bba41502dae140e21b431eeb82e9a9",
    ),
    "19636LA0590008": (
        "H017",
        "e90ae7b79940c2c54680c7d183379882497f828ea8f475bdff2eb364c504379d",
    ),
    "19636LA0610017": (
        "H027",
        "e46f9cdecbd4bf032425684867e257e579af0aecc39162bbafe39ff491fbbac7",
    ),
}
SCOPE = "state='LA' and issuer='19636' and plan in (?,?,?,?)"
REASON = "Only Group entries for this parent HIOS. Other Individual plans share the fee schedule. Preserve network leads and withhold this plan's baseline until independently verified."


def source(tag):
    return f"https://bcbsla.sapphiremrfhub.com/mrfs/202612/2026-11-03_bcbsla_{tag}_ffs_in-network.json.gz"


def review(structures, pid, url):
    total = matched = 0
    peers = set()
    for structure in structures:
        plans = structure["reporting_plans"]
        links = {item["location"] for item in structure.get("in_network_files", [])}
        for plan in plans:
            key = plan["plan_id"]
            if key[:14] == pid:
                require(
                    key == pid
                    and plan["plan_id_type"] == "HIOS"
                    and plan["plan_market_type"] == "Group",
                    "Individual or variant evidence needs review",
                )
                total += 1
                if url in links:
                    require(links == {url}, "Alternate network route")
                    matched += 1
            elif (
                url in links
                and plan["plan_market_type"] == "Individual"
                and plan["plan_id_type"] == "HIOS"
                and key[:10] == pid[:10]
            ):
                peers.add(key)
    require(total == 12 and matched == 4 and peers, "Unexpected mixed index scope")
    return total, matched, len(peers)


def audit(db):
    with zstd.open(ROOT / "archive/blobs/05" / (INDEX + ".json.zst")) as f:
        data = f.read(560051)
    require(hashlib.sha256(data).hexdigest() == INDEX, "HMOLA index drift")
    doc = json.loads(data)
    params = tuple(TARGETS)
    rows = [
        tuple(r)
        for r in db.execute(
            f"""select plan,county,issuer,network,basis,services,negotiated,scoped,denominator
      from offering where {SCOPE} order by plan,county""",
            params,
        )
    ]
    require(signature(rows) == ROSTER, "LA baseline drift")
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
                f"select 1 from {name} where plan in (?,?,?,?) limit 1", params
            ).fetchone(),
            "Independent evidence in " + name,
        )
    records = []
    for pid, (tag, digest) in TARGETS.items():
        url = source(tag)
        require(
            [
                tuple(r)
                for r in db.execute(
                    "select sha,basis from evidence where plan=?", (pid,)
                )
            ]
            == [(digest, "network-name match")]
            and [
                tuple(r)
                for r in db.execute("select url,basis from routes where plan=?", (pid,))
            ]
            == [(url, "network-name match")]
            and db.execute(
                "select 1 from source where url=? and sha=?", (url, digest)
            ).fetchone(),
            "Alternate LA evidence",
        )
        entries, linked, peers = review(doc["reporting_structure"], pid, url)
        (network,) = {r[3] for r in rows if r[0] == pid}
        records.append(
            (
                pid,
                network,
                INDEX,
                INDEX_URL,
                doc["last_updated_on"],
                digest,
                url,
                "2026-11-03",
                entries,
                linked,
                peers,
                REASON,
            )
        )
    totals = (len(rows), sum(r[5] > 0 for r in rows), sum(r[5] for r in rows))
    require(totals == (64, 58, 7293), "Unexpected LA impact")
    return records, totals


def apply(db):
    isolated(db)
    records, totals = audit(db)
    params = tuple(TARGETS)
    with db:
        db.execute(
            """create table if not exists la_market_hold(plan text primary key,network text,index_sha text,index_url text,index_date text,source_sha text,source_url text,snapshot text,group_entries integer,group_fee_entries integer,individual_peer_ids integer,reason text)"""
        )
        db.executemany(
            "insert or replace into la_market_hold values(?,?,?,?,?,?,?,?,?,?,?,?)",
            records,
        )
        db.execute(
            f"""insert into rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped)
         select state,plan,county,network,services,negotiated,scoped from offering where {SCOPE}""",
            params,
        )
        changed = db.execute(
            f"update offering set services=0,negotiated=0,scoped=0 where {SCOPE}",
            params,
        )
        require(changed.rowcount == 64, "LA baseline count changed")
    return totals
